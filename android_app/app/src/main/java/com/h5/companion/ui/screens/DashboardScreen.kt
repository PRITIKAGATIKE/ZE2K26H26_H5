package com.h5.companion.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ExitToApp
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.AttachFile
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Sync
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.h5.companion.data.local.DeliveryStatus
import com.h5.companion.data.local.MessageEntity
import com.h5.companion.data.local.PatientProfileEntity
import com.h5.companion.data.remote.AttachmentMetaDto
import com.h5.companion.data.repository.ConnectionState

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(
    profile: PatientProfileEntity?,
    messages: List<MessageEntity>,
    pendingCount: Int,
    connectionState: ConnectionState,
    errorBanner: String?,
    selectedAttachment: AttachmentMetaDto?,
    onSendMessage: (String, String, Boolean, Boolean) -> Unit,
    onRetryMessage: (String) -> Unit,
    onSyncNow: () -> Unit,
    onMarkRead: (MessageEntity) -> Unit,
    onPickAttachment: (android.content.Context, android.net.Uri) -> Unit,
    onClearAttachment: () -> Unit,
    onClearError: () -> Unit,
    onLogout: () -> Unit
) {
    val context = LocalContext.current
    var draft by remember { mutableStateOf("") }
    var priority by remember { mutableStateOf("normal") }
    var requestAi by remember { mutableStateOf(true) }
    var requestHuman by remember { mutableStateOf(true) }

    val fileLauncher = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) {
            onPickAttachment(context, uri)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Patient Dashboard") },
                actions = {
                    IconButton(onClick = onSyncNow) {
                        Icon(Icons.Default.Sync, contentDescription = "Sync Now")
                    }
                    IconButton(onClick = onLogout) {
                        Icon(Icons.AutoMirrored.Filled.ExitToApp, contentDescription = "Logout")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            // Connection & Sync Status Banner
            val (bannerColor, bannerText) = when (connectionState) {
                ConnectionState.ONLINE -> Color(0xFFE6F4EA) to "ONLINE — Real-time sync active"
                ConnectionState.SYNCHRONISING -> Color(0xFFFFF8E1) to "SYNCHRONISING — Uploading pending messages..."
                ConnectionState.OFFLINE -> Color(0xFFFCE8E6) to "OFFLINE — Messages save locally & sync automatically"
            }
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(bannerColor)
                    .padding(horizontal = 12.dp, vertical = 6.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(bannerText, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
                    Text("Pending: $pendingCount", style = MaterialTheme.typography.labelMedium)
                }
            }

            // Assigned ASHA Summary Card
            if (profile != null) {
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 6.dp)
                ) {
                    Column(modifier = Modifier.padding(10.dp)) {
                        Text(
                            "Patient: ${profile.name} (${profile.patientId}) | ${profile.village}",
                            style = MaterialTheme.typography.bodyMedium,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text(
                            "Assigned ASHA: ${profile.assignedAshaName} (${profile.assignedAshaId}) | Lang: ${profile.preferredLanguage}",
                            style = MaterialTheme.typography.bodySmall
                        )
                    }
                }
            }

            if (!errorBanner.isNullOrBlank()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(Color(0xFFFFEBEE))
                        .padding(horizontal = 12.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(errorBanner, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                    TextButton(onClick = onClearError) { Text("Dismiss") }
                }
            }

            // Message History
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                item { Spacer(modifier = Modifier.height(4.dp)) }
                items(messages, key = { it.messageId }) { msg ->
                    LaunchedEffect(msg.messageId, msg.deliveryStatus) {
                        onMarkRead(msg)
                    }
                    MessageBubble(msg = msg, onRetry = { onRetryMessage(msg.messageId) })
                }
                item { Spacer(modifier = Modifier.height(4.dp)) }
            }

            // Composer & Controls
            Surface(tonalElevation = 3.dp) {
                Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("normal", "important", "urgent").forEach { level ->
                            FilterChip(
                                selected = priority == level,
                                onClick = { priority = level },
                                label = { Text(level.replaceFirstChar { it.uppercase() }) }
                            )
                        }
                    }

                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = requestAi, onCheckedChange = { requestAi = it })
                        Text("Ask H5 Protocol AI", style = MaterialTheme.typography.bodySmall)
                        Spacer(modifier = Modifier.weight(1f))
                        Checkbox(checked = requestHuman, onCheckedChange = { requestHuman = it })
                        Text("Notify ASHA", style = MaterialTheme.typography.bodySmall)
                    }

                    if (selectedAttachment != null) {
                        AssistChip(
                            onClick = onClearAttachment,
                            label = { Text("Attached: ${selectedAttachment.filename} (${selectedAttachment.sizeBytes / 1024} KB) ×") }
                        )
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        IconButton(onClick = { fileLauncher.launch("*/*") }) {
                            Icon(Icons.Default.AttachFile, contentDescription = "Attach file")
                        }
                        OutlinedTextField(
                            value = draft,
                            onValueChange = { draft = it },
                            placeholder = { Text("Write in Hinglish, Hindi, or English...") },
                            maxLines = 3,
                            modifier = Modifier.weight(1f)
                        )
                        IconButton(
                            onClick = {
                                val text = draft.trim()
                                if (text.isNotEmpty()) {
                                    onSendMessage(text, priority, requestAi, requestHuman)
                                    draft = ""
                                }
                            }
                        ) {
                            Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Send")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MessageBubble(msg: MessageEntity, onRetry: () -> Unit) {
    val isMine = msg.senderRole == "patient"
    val alignment = if (isMine) Alignment.End else Alignment.Start
    val bubbleColor = when {
        msg.escalate -> Color(0xFFFFEBEE)
        msg.aiGenerated -> Color(0xFFFFF8E1)
        isMine -> Color(0xFFD9F2E6)
        else -> Color.White
    }

    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = alignment
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = bubbleColor),
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier.widthIn(max = 310.dp)
        ) {
            Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                val roleHeader = when {
                    msg.escalate -> "EMERGENCY PROTOCOL ALERT"
                    msg.aiGenerated -> "H5 AI Assistant (Protocol-Grounded)"
                    isMine -> "You (${msg.priority.uppercase()})"
                    else -> "ASHA (${msg.senderId})"
                }
                Text(roleHeader, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.Bold)
                Text(msg.content, style = MaterialTheme.typography.bodyMedium)

                if (msg.citedSectionIdsCsv.isNotBlank()) {
                    Text(
                        "Citations: ${msg.citedSectionIdsCsv}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.primary
                    )
                }
                if (msg.attachmentFilename != null) {
                    Text(
                        "Attachment: ${msg.attachmentFilename} (${(msg.attachmentSizeBytes ?: 0L) / 1024} KB)",
                        style = MaterialTheme.typography.labelSmall
                    )
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    val statusLabel = when (msg.deliveryStatus) {
                        DeliveryStatus.LOCALLY_SAVED -> "Locally saved"
                        DeliveryStatus.AWAITING_SYNC -> "Awaiting sync"
                        DeliveryStatus.RECEIVED_BY_SERVER -> "Received by server"
                        DeliveryStatus.DELIVERED_TO_RECIPIENT -> "Delivered to ASHA"
                        DeliveryStatus.READ_BY_RECIPIENT -> "Read"
                        DeliveryStatus.FAILED -> "Failed (tap retry)"
                        else -> msg.deliveryStatus
                    }
                    Text(
                        "${msg.clientTimestampIso.take(19).replace("T", " ")} • $statusLabel",
                        style = MaterialTheme.typography.labelSmall
                    )
                    if (msg.deliveryStatus == DeliveryStatus.FAILED || msg.syncStatus == "failed") {
                        IconButton(onClick = onRetry) {
                            Icon(Icons.Default.Refresh, contentDescription = "Retry")
                        }
                    }
                }
            }
        }
    }
}
