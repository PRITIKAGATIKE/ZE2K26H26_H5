package com.h5.companion.ui.viewmodel

import android.app.Application
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.h5.companion.H5PatientApp
import com.h5.companion.data.local.DeliveryStatus
import com.h5.companion.data.local.MessageEntity
import com.h5.companion.data.local.PatientProfileEntity
import com.h5.companion.data.remote.AshaDirectoryItem
import com.h5.companion.data.remote.AttachmentMetaDto
import com.h5.companion.data.repository.ConnectionState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class PatientViewModel(application: Application) : AndroidViewModel(application) {

    private val app = application as H5PatientApp
    private val repo = app.repository
    private val session = app.sessionStore

    private val _patientId = MutableStateFlow(session.getPatientId())
    val patientId: StateFlow<String?> = _patientId

    private val _baseUrl = MutableStateFlow(session.getBaseUrl())
    val baseUrl: StateFlow<String> = _baseUrl

    private val _ashas = MutableStateFlow<List<AshaDirectoryItem>>(emptyList())
    val ashas: StateFlow<List<AshaDirectoryItem>> = _ashas

    private val _authLoading = MutableStateFlow(false)
    val authLoading: StateFlow<Boolean> = _authLoading

    private val _errorBanner = MutableStateFlow<String?>(null)
    val errorBanner: StateFlow<String?> = _errorBanner

    private val _selectedAttachment = MutableStateFlow<AttachmentMetaDto?>(null)
    val selectedAttachment: StateFlow<AttachmentMetaDto?> = _selectedAttachment

    val connectionState: StateFlow<ConnectionState> = combine(
        repo.connectivityObserver.observeOnline(),
        repo.syncing
    ) { online, syncing ->
        when {
            !online -> ConnectionState.OFFLINE
            syncing -> ConnectionState.SYNCHRONISING
            else -> ConnectionState.ONLINE
        }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), ConnectionState.OFFLINE)

    @Suppress("OPT_IN_USAGE")
    val profile: StateFlow<PatientProfileEntity?> = _patientId
        .flatMapLatest { pid ->
            if (pid.isNullOrBlank()) flowOf(null) else repo.observeProfile(pid)
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), null)

    @Suppress("OPT_IN_USAGE")
    val messages: StateFlow<List<MessageEntity>> = profile
        .flatMapLatest { p ->
            repo.observeMessages(p?.conversationId ?: session.getConversationId())
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    @Suppress("OPT_IN_USAGE")
    val pendingCount: StateFlow<Int> = profile
        .flatMapLatest { p ->
            repo.observePendingCount(p?.conversationId ?: session.getConversationId())
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0)

    init {
        refreshAshas()

        // Automatically trigger sync + WebSocket reconnect when network returns
        viewModelScope.launch {
            repo.connectivityObserver.observeOnline().collect { online ->
                if (online && !session.getPatientId().isNullOrBlank() && !session.getToken().isNullOrBlank()) {
                    repo.syncPendingAndPull()
                    repo.webSocketManager.connect()
                }
            }
        }

        // Listen to live WebSocket pushes
        viewModelScope.launch {
            repo.webSocketManager.events.collect { event ->
                repo.handleWsEvent(event)
            }
        }
    }

    fun updateBaseUrl(url: String) {
        session.setBaseUrl(url)
        _baseUrl.value = session.getBaseUrl()
        refreshAshas()
    }

    fun refreshAshas() {
        viewModelScope.launch {
            try {
                _ashas.value = repo.fetchAshas()
                _errorBanner.value = null
            } catch (e: Exception) {
                _errorBanner.value = "Backend offline (${e.message ?: "unreachable"}). Offline messages still queue locally."
            }
        }
    }

    fun clearError() {
        _errorBanner.value = null
    }

    fun register(
        patientId: String,
        name: String,
        village: String,
        ashaId: String?,
        language: String,
        contact: String?,
        passcode: String
    ) {
        viewModelScope.launch {
            _authLoading.value = true
            _errorBanner.value = null
            val res = repo.registerPatient(patientId, name, village, ashaId, language, contact, passcode)
            _authLoading.value = false
            res.onSuccess {
                _patientId.value = it.patientId
            }.onFailure {
                _errorBanner.value = it.message ?: "Registration failed"
            }
        }
    }

    fun login(patientId: String, passcode: String) {
        viewModelScope.launch {
            _authLoading.value = true
            _errorBanner.value = null
            val res = repo.loginPatient(patientId, passcode)
            _authLoading.value = false
            res.onSuccess {
                _patientId.value = it.patientId
            }.onFailure {
                _errorBanner.value = it.message ?: "Login failed"
            }
        }
    }

    fun logout() {
        viewModelScope.launch {
            repo.logout()
            _patientId.value = null
            _selectedAttachment.value = null
        }
    }

    fun sendMessage(
        content: String,
        priority: String,
        requestAiResponse: Boolean,
        requestHumanAsha: Boolean
    ) {
        if (content.isBlank()) return
        val attach = _selectedAttachment.value
        _selectedAttachment.value = null
        viewModelScope.launch {
            repo.sendMessage(
                content = content,
                priority = priority,
                requestAiResponse = requestAiResponse,
                requestHumanAsha = requestHumanAsha,
                attachment = attach
            )
        }
    }

    fun retryMessage(messageId: String) {
        viewModelScope.launch {
            repo.retryMessage(messageId)
        }
    }

    fun syncNow() {
        viewModelScope.launch {
            val ok = repo.syncPendingAndPull()
            if (!ok) {
                _errorBanner.value = "Sync deferred — backend unreachable or offline."
            } else {
                _errorBanner.value = null
            }
        }
    }

    fun markIncomingRead(msg: MessageEntity) {
        val myId = _patientId.value ?: return
        if (msg.receiverId == myId && msg.deliveryStatus != DeliveryStatus.READ_BY_RECIPIENT) {
            viewModelScope.launch {
                repo.acknowledgeIncoming(msg.messageId, DeliveryStatus.READ_BY_RECIPIENT)
            }
        }
    }

    fun attachUri(context: Context, uri: Uri) {
        val maxBytes = 2L * 1024L * 1024L
        var name = "attachment"
        var size = 0L
        val mime = context.contentResolver.getType(uri) ?: "application/octet-stream"
        context.contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                if (nameIdx >= 0) name = cursor.getString(nameIdx) ?: name
                if (sizeIdx >= 0) size = cursor.getLong(sizeIdx)
            }
        }
        if (size > maxBytes) {
            _errorBanner.value = "Attachment exceeds 2 MB limit (${size / 1024} KB)."
            return
        }
        if (!mime.startsWith("image/") && mime != "application/pdf" && !mime.startsWith("text/")) {
            _errorBanner.value = "Only image, PDF, or text attachments are allowed."
            return
        }
        _selectedAttachment.value = AttachmentMetaDto(filename = name, mimeType = mime, sizeBytes = size)
    }

    fun clearAttachment() {
        _selectedAttachment.value = null
    }
}
