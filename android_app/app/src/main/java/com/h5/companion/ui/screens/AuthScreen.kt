package com.h5.companion.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.h5.companion.data.remote.AshaDirectoryItem
import java.util.UUID

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AuthScreen(
    baseUrl: String,
    ashas: List<AshaDirectoryItem>,
    loading: Boolean,
    errorMessage: String?,
    onUpdateBaseUrl: (String) -> Unit,
    onLogin: (String, String) -> Unit,
    onRegister: (String, String, String, String?, String, String?, String) -> Unit
) {
    var tabIndex by remember { mutableIntStateOf(0) }
    var urlInput by remember(baseUrl) { mutableStateOf(baseUrl) }

    Scaffold(
        topBar = {
            TopAppBar(title = { Text("H5 Patient Companion") })
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Backend Server URL", style = MaterialTheme.typography.titleSmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = urlInput,
                            onValueChange = { urlInput = it },
                            label = { Text("FastAPI URL") },
                            singleLine = true,
                            modifier = Modifier.weight(1f)
                        )
                        OutlinedButton(onClick = { onUpdateBaseUrl(urlInput) }) {
                            Text("Save")
                        }
                    }
                    Text(
                        "Emulator: http://10.0.2.2:8000 | USB adb reverse: http://127.0.0.1:8000",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            }

            if (!errorMessage.isNullOrBlank()) {
                Card(modifier = Modifier.fillMaxWidth()) {
                    Text(
                        text = errorMessage,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier.padding(12.dp)
                    )
                }
            }

            TabRow(selectedTabIndex = tabIndex) {
                Tab(selected = tabIndex == 0, onClick = { tabIndex = 0 }, text = { Text("Register Patient") })
                Tab(selected = tabIndex == 1, onClick = { tabIndex = 1 }, text = { Text("Patient Login") })
            }

            if (tabIndex == 0) {
                var patientId by remember { mutableStateOf("P-" + UUID.randomUUID().toString().take(6).uppercase()) }
                var name by remember { mutableStateOf("") }
                var village by remember { mutableStateOf("Amrapur") }
                var language by remember { mutableStateOf("hi-Latn") }
                var contact by remember { mutableStateOf("") }
                var passcode by remember { mutableStateOf("1234") }
                var selectedAshaId by remember(ashas) { mutableStateOf(ashas.firstOrNull()?.ashaId ?: "") }
                var expanded by remember { mutableStateOf(false) }

                OutlinedTextField(
                    value = patientId,
                    onValueChange = { patientId = it },
                    label = { Text("Unique Patient ID") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("Full Name") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = village,
                    onValueChange = { village = it },
                    label = { Text("Village / Location") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )

                ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = !expanded }) {
                    val selectedLabel = ashas.firstOrNull { it.ashaId == selectedAshaId }
                        ?.let { "${it.ashaId} — ${it.name} (${it.villages.joinToString()})" }
                        ?: selectedAshaId.ifBlank { "Auto-assign by village" }
                    OutlinedTextField(
                        value = selectedLabel,
                        onValueChange = {},
                        readOnly = true,
                        label = { Text("Assigned ASHA Worker") },
                        trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
                        modifier = Modifier.menuAnchor().fillMaxWidth()
                    )
                    ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                        ashas.forEach { asha ->
                            DropdownMenuItem(
                                text = { Text("${asha.ashaId} — ${asha.name} (${asha.villages.joinToString()})") },
                                onClick = {
                                    selectedAshaId = asha.ashaId
                                    if (asha.villages.isNotEmpty()) {
                                        village = asha.villages.first()
                                    }
                                    expanded = false
                                }
                            )
                        }
                    }
                }

                OutlinedTextField(
                    value = language,
                    onValueChange = { language = it },
                    label = { Text("Preferred Language (e.g. hi-Latn, hi, mr, en)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = contact,
                    onValueChange = { contact = it },
                    label = { Text("Optional Contact Info") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = passcode,
                    onValueChange = { passcode = it },
                    label = { Text("Passcode (min 4 chars)") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )

                Button(
                    onClick = {
                        onRegister(
                            patientId,
                            name,
                            village,
                            selectedAshaId.ifBlank { null },
                            language,
                            contact.ifBlank { null },
                            passcode
                        )
                    },
                    enabled = !loading && patientId.isNotBlank() && name.isNotBlank() && village.isNotBlank(),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    if (loading) CircularProgressIndicator(modifier = Modifier.height(18.dp))
                    else Text("Register & Open Conversation")
                }
            } else {
                var loginId by remember { mutableStateOf("") }
                var loginPass by remember { mutableStateOf("1234") }

                OutlinedTextField(
                    value = loginId,
                    onValueChange = { loginId = it },
                    label = { Text("Patient ID (e.g. M-KRE3GIWS or P-...)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = loginPass,
                    onValueChange = { loginPass = it },
                    label = { Text("Passcode") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(modifier = Modifier.height(4.dp))
                Button(
                    onClick = { onLogin(loginId, loginPass) },
                    enabled = !loading && loginId.isNotBlank() && loginPass.isNotBlank(),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    if (loading) CircularProgressIndicator(modifier = Modifier.height(18.dp))
                    else Text("Sign In")
                }
            }
        }
    }
}
