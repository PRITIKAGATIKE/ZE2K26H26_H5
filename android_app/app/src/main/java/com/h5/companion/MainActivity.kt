package com.h5.companion

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.lifecycle.viewmodel.compose.viewModel
import com.h5.companion.ui.screens.AuthScreen
import com.h5.companion.ui.screens.DashboardScreen
import com.h5.companion.ui.theme.H5Theme
import com.h5.companion.ui.viewmodel.PatientViewModel

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            H5Theme {
                val vm: PatientViewModel = viewModel()
                val patientId by vm.patientId.collectAsState()
                val baseUrl by vm.baseUrl.collectAsState()
                val ashas by vm.ashas.collectAsState()
                val loading by vm.authLoading.collectAsState()
                val errorBanner by vm.errorBanner.collectAsState()

                if (patientId.isNullOrBlank()) {
                    AuthScreen(
                        baseUrl = baseUrl,
                        ashas = ashas,
                        loading = loading,
                        errorMessage = errorBanner,
                        onUpdateBaseUrl = vm::updateBaseUrl,
                        onLogin = vm::login,
                        onRegister = vm::register
                    )
                } else {
                    val profile by vm.profile.collectAsState()
                    val messages by vm.messages.collectAsState()
                    val pendingCount by vm.pendingCount.collectAsState()
                    val connState by vm.connectionState.collectAsState()
                    val selectedAttachment by vm.selectedAttachment.collectAsState()

                    DashboardScreen(
                        profile = profile,
                        messages = messages,
                        pendingCount = pendingCount,
                        connectionState = connState,
                        errorBanner = errorBanner,
                        selectedAttachment = selectedAttachment,
                        onSendMessage = vm::sendMessage,
                        onRetryMessage = vm::retryMessage,
                        onSyncNow = vm::syncNow,
                        onMarkRead = vm::markIncomingRead,
                        onPickAttachment = vm::attachUri,
                        onClearAttachment = vm::clearAttachment,
                        onClearError = vm::clearError,
                        onLogout = vm::logout
                    )
                }
            }
        }
    }
}
