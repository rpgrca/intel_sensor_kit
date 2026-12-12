package com.intelsensorkit.app.ui

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.intelsensorkit.app.BaseToolsActivity
import com.intelsensorkit.app.data.AppSettings
import com.intelsensorkit.app.data.Kit
import java.util.Locale
import kotlin.math.roundToInt

private val MODES = listOf("off", "cool", "heat", "dry", "fan", "auto")
private val FANS = listOf("low", "medium", "high", "auto")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppScreen(viewModel: KitViewModel) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    var showSettings by rememberSaveable { mutableStateOf(false) }
    val context = LocalContext.current

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("Intel Sensor Kit")
                        Text(
                            if (state.connected) "Live updates" else "Not streaming",
                            style = MaterialTheme.typography.labelSmall,
                            color = if (state.connected) {
                                Color(0xFF2E9E5B)
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        )
                    }
                },
                actions = {
                    TextButton(
                        onClick = {
                            context.startActivity(
                                Intent(context, BaseToolsActivity::class.java),
                            )
                        },
                    ) { Text("Base") }
                    TextButton(onClick = viewModel::refresh) { Text("Refresh") }
                    TextButton(
                        onClick = { showSettings = !showSettings },
                    ) {
                        Text(if (showSettings) "Close" else "Settings")
                    }
                },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            state.error?.let { message ->
                ErrorBanner(message, onDismiss = viewModel::clearError)
            }

            if (showSettings || state.kits.isEmpty()) {
                SettingsCard(
                    settings = state.settings,
                    onSave = { url, token ->
                        viewModel.saveSettings(url, token)
                        showSettings = false
                    },
                )
            }

            if (state.loading) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }

            if (state.kits.isEmpty() && !state.loading && !showSettings) {
                Card(modifier = Modifier.fillMaxWidth()) {
                    Column(
                        modifier = Modifier.padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Text("No kits yet", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Check the server URL and token, then tap Refresh.",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                }
            }

            state.kits.forEach { kit ->
                KitCard(
                    kit = kit,
                    busy = state.busyKit == kit.name,
                    onTurnOn = { viewModel.turnOn(kit.name) },
                    onTurnOff = { viewModel.turnOff(kit.name) },
                    onMode = { mode -> viewModel.setMode(kit.name, mode) },
                    onFan = { fan -> viewModel.setFan(kit.name, fan) },
                    onAdjust = { delta -> viewModel.adjustTarget(kit, delta) },
                    onResync = { viewModel.resync(kit.name) },
                    onReport = {
                        val url = viewModel.reportUrl(kit.name)
                        try {
                            context.startActivity(
                                Intent(Intent.ACTION_VIEW, Uri.parse(url)),
                            )
                        } catch (error: ActivityNotFoundException) {
                            Toast.makeText(
                                context,
                                "No browser available for the report",
                                Toast.LENGTH_SHORT,
                            ).show()
                        }
                    },
                )
            }

            Spacer(modifier = Modifier.height(8.dp))
        }
    }
}

@Composable
private fun ErrorBanner(message: String, onDismiss: () -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.errorContainer,
        ),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                message,
                modifier = Modifier.weight(1f),
                color = MaterialTheme.colorScheme.onErrorContainer,
                style = MaterialTheme.typography.bodyMedium,
            )
            TextButton(onClick = onDismiss) { Text("Dismiss") }
        }
    }
}

@Composable
private fun SettingsCard(
    settings: AppSettings,
    onSave: (String, String) -> Unit,
) {
    var url by remember(settings) { mutableStateOf(settings.serverUrl) }
    var token by remember(settings) { mutableStateOf(settings.token) }
    var revealToken by remember { mutableStateOf(false) }

    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("Daemon connection", style = MaterialTheme.typography.titleMedium)
            Text(
                "Emulator: http://10.0.2.2:8787. Phone: use the computer's LAN " +
                    "address and set http.host to 0.0.0.0 in the daemon config.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            OutlinedTextField(
                value = url,
                onValueChange = { url = it },
                label = { Text("Server URL") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            )
            OutlinedTextField(
                value = token,
                onValueChange = { token = it },
                label = { Text("API token") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                ),
                visualTransformation = if (revealToken) {
                    VisualTransformation.None
                } else {
                    PasswordVisualTransformation()
                },
                trailingIcon = {
                    TextButton(onClick = { revealToken = !revealToken }) {
                        Text(if (revealToken) "Hide" else "Show")
                    }
                },
            )
            Button(
                onClick = { onSave(url, token) },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Save and connect")
            }
        }
    }
}

@Composable
private fun KitCard(
    kit: Kit,
    busy: Boolean,
    onTurnOn: () -> Unit,
    onTurnOff: () -> Unit,
    onMode: (String) -> Unit,
    onFan: (String) -> Unit,
    onAdjust: (Double) -> Unit,
    onResync: () -> Unit,
    onReport: () -> Unit,
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(10.dp)
                        .background(
                            color = if (kit.online) {
                                Color(0xFF2E9E5B)
                            } else {
                                Color(0xFFB0BAC5)
                            },
                            shape = CircleShape,
                        ),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(kit.name, style = MaterialTheme.typography.titleMedium)
                    Text(
                        listOfNotNull(
                            kit.model,
                            kit.firmware?.let { "fw $it" },
                            kit.host,
                        ).joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (!kit.online) {
                    Text(
                        "offline",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            val status = kit.status
            if (status == null) {
                Text(
                    "Waiting for the first status update…",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                return@Column
            }

            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                TemperatureBlock(
                    label = "Measured",
                    value = status.measuredTemperature,
                    modifier = Modifier.weight(1f),
                )
                TemperatureBlock(
                    label = "Target",
                    value = status.targetTemperature,
                    modifier = Modifier.weight(1f),
                )
            }

            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    "${status.mode.replaceFirstChar { it.titlecase() }} · " +
                        "fan ${status.fan}",
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.weight(1f),
                )
                FilledTonalButton(
                    onClick = { onAdjust(-0.5) },
                    enabled = !busy,
                    contentPadding = PaddingValues(horizontal = 12.dp),
                ) { Text("−") }
                FilledTonalButton(
                    onClick = { onAdjust(0.5) },
                    enabled = !busy,
                    contentPadding = PaddingValues(horizontal = 12.dp),
                ) { Text("+") }
            }

            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                MODES.forEach { mode ->
                    FilterChip(
                        selected = status.mode == mode,
                        onClick = { onMode(mode) },
                        enabled = !busy,
                        label = { Text(mode) },
                    )
                }
            }

            Row(
                modifier = Modifier.horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                FANS.forEach { fan ->
                    FilterChip(
                        selected = status.fan == fan,
                        onClick = { onFan(fan) },
                        enabled = !busy,
                        label = { Text(fan) },
                    )
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Button(
                    onClick = onTurnOn,
                    enabled = !busy,
                    modifier = Modifier.weight(1f),
                ) { Text("On") }
                OutlinedButton(
                    onClick = onTurnOff,
                    enabled = !busy,
                    modifier = Modifier.weight(1f),
                ) { Text("Off") }
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = onResync,
                    enabled = !busy,
                    modifier = Modifier.weight(1f),
                ) { Text("Resync") }
                OutlinedButton(
                    onClick = onReport,
                    modifier = Modifier.weight(1f),
                ) { Text("Report") }
            }

            kit.ir?.let { ir ->
                val age = ir.ageSeconds
                    ?.let { " · updated ${it.roundToInt()}s ago" }
                    ?: ""
                val text = when {
                    !ir.present -> "IR unit: offline or battery missing$age"
                    ir.lowBattery -> "IR unit: battery low (${ir.battery} mV)$age"
                    else -> "IR unit: RSSI ${ir.rssi} · battery ${ir.battery} mV$age"
                }
                Text(
                    text,
                    style = MaterialTheme.typography.bodySmall,
                    color = when {
                        !ir.present -> MaterialTheme.colorScheme.error
                        ir.lowBattery -> MaterialTheme.colorScheme.secondary
                        else -> MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }
        }
    }
}

@Composable
private fun TemperatureBlock(
    label: String,
    value: Double,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier) {
        Text(
            label,
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            String.format(Locale.US, "%.1f °C", value),
            style = MaterialTheme.typography.headlineMedium,
        )
    }
}
