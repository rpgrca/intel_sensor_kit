package com.intelsensorkit.app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.intelsensorkit.app.data.AtTerminator
import com.intelsensorkit.app.data.AtTransport
import com.intelsensorkit.app.data.BaseTools
import com.intelsensorkit.app.ui.BaseToolsState
import com.intelsensorkit.app.ui.BaseToolsViewModel
import com.intelsensorkit.app.ui.IntelSensorKitTheme
import java.util.Locale

class BaseToolsActivity : ComponentActivity() {
    private val viewModel: BaseToolsViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            IntelSensorKitTheme {
                BaseToolsScreen(viewModel, onBack = ::finish)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BaseToolsScreen(
    viewModel: BaseToolsViewModel,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var revealPassword by remember { mutableStateOf(false) }
    var confirmFlash by remember { mutableStateOf(false) }
    var tab by rememberSaveable { mutableStateOf(0) }
    var confirmJoin by remember { mutableStateOf(false) }
    val pickFirmware = androidx.activity.compose.rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) viewModel.loadFirmware(uri)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Base tools") },
                navigationIcon = {
                    TextButton(onClick = onBack) { Text("Back") }
                },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            WarningCard()

            Card(modifier = Modifier.fillMaxWidth()) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text("Base address", style = MaterialTheme.typography.titleMedium)
                    OutlinedTextField(
                        value = state.host,
                        onValueChange = viewModel::setHost,
                        label = { Text("IP or host") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                            keyboardType = KeyboardType.Uri,
                        ),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(
                            onClick = { viewModel.setHost(BaseTools.DEFAULT_HOST) },
                        ) { Text(BaseTools.DEFAULT_HOST) }
                        OutlinedButton(
                            onClick = { viewModel.setHost(BaseTools.MODULE_HOST) },
                        ) { Text(BaseTools.MODULE_HOST) }
                    }
                    Text(
                        "Use ${BaseTools.DEFAULT_HOST} while the phone is on the " +
                            "base AP, or the base's LAN address once it is on the " +
                            "home Wi-Fi. AP hosts are ${BaseTools.DEFAULT_HOST} " +
                            "and ${BaseTools.MODULE_HOST}; the web page is " +
                            "/iweb.html.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            TabRow(selectedTabIndex = tab) {
                Tab(
                    selected = tab == 0,
                    onClick = { tab = 0 },
                    text = { Text("Wi-Fi setup") },
                )
                Tab(
                    selected = tab == 1,
                    onClick = { tab = 1 },
                    text = { Text("Advanced") },
                )
            }

            if (tab == 0) {
                WifiSetupCard(
                    state = state,
                    viewModel = viewModel,
                    onRequestJoin = { confirmJoin = true },
                )
            } else {
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        "Web login (HF-LPB100)",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        "Retrieve and Set use AT+WEBU over UDP 48899. Query works on " +
                            "this build; some HPA-4911 revisions reject Set with " +
                            "+ERR=-1, so a UART/factory-reset path may be required. " +
                            "Reset default sets admin/admin.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedTextField(
                        value = state.username,
                        onValueChange = viewModel::setUsername,
                        label = { Text("Web username") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = state.password,
                        onValueChange = viewModel::setPassword,
                        label = { Text("Web password") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                            keyboardType = KeyboardType.Password,
                        ),
                        visualTransformation = if (revealPassword) {
                            VisualTransformation.None
                        } else {
                            PasswordVisualTransformation()
                        },
                        trailingIcon = {
                            TextButton(
                                onClick = { revealPassword = !revealPassword },
                            ) {
                                Text(if (revealPassword) "Hide" else "Show")
                            }
                        },
                    )
                    OutlinedTextField(
                        value = state.atPort,
                        onValueChange = viewModel::setAtPort,
                        label = { Text("AT port") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                            keyboardType = KeyboardType.Number,
                        ),
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(
                            onClick = viewModel::queryWebLogin,
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Retrieve") }
                        Button(
                            onClick = viewModel::setWebLogin,
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Set on base") }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedButton(
                            onClick = viewModel::resetWebLogin,
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Reset default") }
                        OutlinedButton(
                            onClick = viewModel::checkWebLogin,
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Test login") }
                    }
                    OutlinedButton(
                        onClick = viewModel::rebootModule,
                        enabled = !state.busy,
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Reboot module after setting (AT+Z)") }
                    state.atResponse?.let { response ->
                        Text(
                            "AT response: $response",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Button(
                        onClick = {
                            context.startActivity(
                                Intent(context, WebViewActivity::class.java)
                                    .putExtra(WebViewActivity.EXTRA_URL, viewModel.webUrl())
                                    .putExtra(
                                        WebViewActivity.EXTRA_USERNAME,
                                        state.username,
                                    )
                                    .putExtra(
                                        WebViewActivity.EXTRA_PASSWORD,
                                        state.password,
                                    ),
                            )
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Open iweb.html") }
                }
            }

            Card(modifier = Modifier.fillMaxWidth()) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        "AT console",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        "Send any command to the HF-LPB100. Discovery is a short " +
                            "handshake: HF-A11ASSISTHREAD, then +ok, then the AT " +
                            "command on the same UDP session. The +ok reply (often " +
                            "+ERR=-1 on this firmware) is read and discarded so it " +
                            "cannot shift the next command. AT+H is collected until " +
                            "quiet. Broadcast is off by default; turn it on only " +
                            "when you intentionally want every base to answer.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedTextField(
                        value = state.atCommand,
                        onValueChange = viewModel::setAtCommand,
                        label = { Text("Command") },
                        singleLine = true,
                        textStyle = TextStyle(fontFamily = FontFamily.Monospace),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Button(
                            onClick = viewModel::discover,
                            enabled = !state.busy,
                            modifier = Modifier.weight(3f),
                            contentPadding = PaddingValues(horizontal = 4.dp),
                        ) {
                            Text(
                                "HF-A11ASSISTHREAD",
                                maxLines = 1,
                                softWrap = false,
                                style = MaterialTheme.typography.labelMedium,
                            )
                        }
                        Button(
                            onClick = viewModel::acknowledge,
                            enabled = !state.busy && state.lastSource != null,
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("+ok", maxLines = 1, softWrap = false)
                        }
                    }
                    Text(
                        if (state.atModeReady) {
                            "AT mode ready — send immediately"
                        } else {
                            "AT mode inactive — Discover then +ok, or enable Auto +ok"
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = if (state.atModeReady) {
                            MaterialTheme.colorScheme.primary
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        },
                    )
                    Row(
                        modifier = Modifier.horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        listOf(
                            "AT+WEBU",
                            "AT+VER",
                            "AT+H",
                            "AT+WEBSWITCH",
                            "AT+UPURL",
                            "AT+Z",
                        ).forEach { preset ->
                            FilterChip(
                                selected = state.atCommand == preset,
                                onClick = { viewModel.setAtCommand(preset) },
                                label = { Text(preset) },
                            )
                        }
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            "Last: ${state.lastSource ?: "none"}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                        )
                        Checkbox(
                            checked = state.autoAck,
                            onCheckedChange = viewModel::setAutoAck,
                        )
                        Text("Auto +ok", style = MaterialTheme.typography.bodySmall)
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        FilterChip(
                            selected = state.atTransport == AtTransport.UDP,
                            onClick = {
                                viewModel.setAtTransport(AtTransport.UDP)
                            },
                            label = { Text("UDP") },
                        )
                        FilterChip(
                            selected = state.atTransport == AtTransport.TCP,
                            onClick = {
                                viewModel.setAtTransport(AtTransport.TCP)
                            },
                            label = { Text("TCP") },
                        )
                        Spacer(modifier = Modifier.weight(1f))
                        Checkbox(
                            checked = state.atBroadcast,
                            onCheckedChange = viewModel::setAtBroadcast,
                            enabled = state.atTransport == AtTransport.UDP,
                        )
                        Text("Broadcast", style = MaterialTheme.typography.bodySmall)
                    }
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Text(
                            "Append",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        AtTerminator.entries.forEach { terminator ->
                            FilterChip(
                                selected = state.atTerminator == terminator,
                                onClick = {
                                    viewModel.setAtTerminator(terminator)
                                },
                                label = {
                                    Text(
                                        when (terminator) {
                                            AtTerminator.NONE -> "None"
                                            AtTerminator.CR -> "CR"
                                            AtTerminator.CRLF -> "CRLF"
                                        },
                                    )
                                },
                            )
                        }
                    }
                    Button(
                        onClick = viewModel::sendAtCommand,
                        enabled = !state.busy && state.atCommand.isNotBlank(),
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Send command") }
                    if (state.atOutput.isNotBlank()) {
                        HorizontalDivider()
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                "Output",
                                style = MaterialTheme.typography.titleSmall,
                                modifier = Modifier.weight(1f),
                            )
                            TextButton(onClick = viewModel::clearAtOutput) {
                                Text("Clear")
                            }
                        }
                        Text(
                            "UDP replies may arrive late, be missed, or be affected " +
                                "by other commands.",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        SelectionContainer {
                            val commentColor = MaterialTheme.colorScheme.onSurfaceVariant
                            val output = remember(state.atOutput, commentColor) {
                                buildAnnotatedString {
                                    state.atOutput.lineSequence()
                                        .forEachIndexed { index, line ->
                                            if (index > 0) append('\n')
                                            if (line.startsWith("//")) {
                                                withStyle(
                                                    SpanStyle(
                                                        fontStyle = FontStyle.Italic,
                                                        color = commentColor,
                                                    ),
                                                ) {
                                                    append(line)
                                                }
                                            } else {
                                                append(line)
                                            }
                                        }
                                }
                            }
                            Text(
                                output,
                                style = MaterialTheme.typography.bodySmall,
                                fontFamily = FontFamily.Monospace,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .heightIn(max = 240.dp)
                                    .verticalScroll(rememberScrollState()),
                            )
                        }
                    }
                }
            }

            HorizontalDivider()

            Card(modifier = Modifier.fillMaxWidth()) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        "Firmware (HPA-4911)",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        "The official image is HPA-4911 1.0.0.17. Keep the file " +
                            "as the rollback image. Download needs internet; " +
                            "Choose .bin works offline. Only flash while connected " +
                            "to the base AP and with stable power.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = viewModel::downloadFirmware,
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Download official") }
                        OutlinedButton(
                            onClick = {
                                pickFirmware.launch(
                                    arrayOf("application/octet-stream", "*/*"),
                                )
                            },
                            enabled = !state.busy,
                            modifier = Modifier.weight(1f),
                        ) { Text("Choose .bin") }
                    }
                    state.firmwareName?.let { name ->
                        Text(
                            "$name · ${formatSize(state.firmwareSize)}",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                    Button(
                        onClick = { confirmFlash = true },
                        enabled = !state.busy && state.firmwareData != null,
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text("Flash firmware") }
                }
            }
            }

            if (state.busy) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }
            state.message?.let { message ->
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                    ),
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            message,
                            modifier = Modifier.weight(1f),
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        TextButton(onClick = viewModel::clearMessages) {
                            Text("Dismiss")
                        }
                    }
                }
            }
            state.error?.let { error ->
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.errorContainer,
                    ),
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            error,
                            modifier = Modifier.weight(1f),
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        TextButton(onClick = viewModel::clearMessages) {
                            Text("Dismiss")
                        }
                    }
                }
            }
        }
    }

    if (confirmJoin) {
        AlertDialog(
            onDismissRequest = { confirmJoin = false },
            title = { Text("Join ${state.wifiSsid}?") },
            text = {
                Text(
                    "The base will reboot and the BGH setup AP will disappear. " +
                        "Reconnect the phone to ${state.wifiSsid} and check the " +
                        "router or the daemon Resync button.\n\n" +
                        "The Wi-Fi password is sent only to the base over local " +
                        "UDP and is not written to the AT log.",
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmJoin = false
                        viewModel.joinWifi()
                    },
                ) { Text("Join") }
            },
            dismissButton = {
                TextButton(onClick = { confirmJoin = false }) {
                    Text("Cancel")
                }
            },
        )
    }

    if (confirmFlash) {
        val name = state.firmwareName ?: "firmware"
        AlertDialog(
            onDismissRequest = { confirmFlash = false },
            title = { Text("Flash firmware?") },
            text = {
                Text(
                    "Upload $name (${formatSize(state.firmwareSize)}) to " +
                        "${state.host}/data_success.html?\n\n" +
                        "Do not disconnect power. The base will reboot. If this is " +
                        "the wrong image, recovery may require the UART or flash " +
                        "programmer.",
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmFlash = false
                        viewModel.uploadFirmware()
                    },
                ) { Text("Flash") }
            },
            dismissButton = {
                TextButton(onClick = { confirmFlash = false }) {
                    Text("Cancel")
                }
            },
        )
    }
}

@Composable
private fun WifiSetupCard(
    state: BaseToolsState,
    viewModel: BaseToolsViewModel,
    onRequestJoin: () -> Unit,
) {
    var revealWifiPassword by remember { mutableStateOf(false) }
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("Wi-Fi setup", style = MaterialTheme.typography.titleMedium)
            Text(
                "Connect the phone to the base AP (BGH-…). The base is " +
                    "${BaseTools.DEFAULT_HOST} in AP mode. After Join, the AP " +
                    "disappears; reconnect the phone to your home 2.4 GHz Wi-Fi.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                "Join sends the binary subcommand 3 to the base MCU and waits " +
                    "for the 0x80 acknowledgment. AT+WSSSID/WSKEY only change " +
                    "the Wi-Fi module and do not finish provisioning.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = viewModel::scanWifi,
                    enabled = !state.busy,
                ) { Text("Scan networks") }
                Text(
                    state.wifiMac?.let { "MAC $it" } ?: "MAC unknown",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
            }
            if (state.wifiNetworks.isNotEmpty()) {
                Text(
                    "Tap a network to fill the fields",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                state.wifiNetworks.forEach { network ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                viewModel.setWifiSsid(network.ssid)
                                viewModel.setWifiSecurity(network.security)
                                viewModel.setWifiEncryption(network.encryption)
                            }
                            .padding(vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            network.ssid,
                            style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.weight(1f),
                        )
                        Text(
                            "${securityLabel(network.security)}/" +
                                "${encryptionLabel(network.encryption)} · " +
                                "${network.rssi}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                HorizontalDivider()
            }
            OutlinedTextField(
                value = state.wifiSsid,
                onValueChange = viewModel::setWifiSsid,
                label = { Text("SSID") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = state.wifiPassword,
                onValueChange = viewModel::setWifiPassword,
                label = { Text("Wi-Fi password") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                ),
                visualTransformation = if (revealWifiPassword) {
                    VisualTransformation.None
                } else {
                    PasswordVisualTransformation()
                },
                trailingIcon = {
                    TextButton(
                        onClick = { revealWifiPassword = !revealWifiPassword },
                    ) {
                        Text(if (revealWifiPassword) "Hide" else "Show")
                    }
                },
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    "Security",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                FilterChip(
                    selected = state.wifiSecurity == 0,
                    onClick = { viewModel.setWifiSecurity(0) },
                    label = { Text("Open") },
                )
                FilterChip(
                    selected = state.wifiSecurity == 3,
                    onClick = { viewModel.setWifiSecurity(3) },
                    label = { Text("WPA2") },
                )
            }
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    "Encryption",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                FilterChip(
                    selected = state.wifiEncryption == 0,
                    onClick = { viewModel.setWifiEncryption(0) },
                    label = { Text("None") },
                )
                FilterChip(
                    selected = state.wifiEncryption == 3,
                    onClick = { viewModel.setWifiEncryption(3) },
                    label = { Text("TKIP") },
                )
                FilterChip(
                    selected = state.wifiEncryption == 4,
                    onClick = { viewModel.setWifiEncryption(4) },
                    label = { Text("AES") },
                )
            }
            Button(
                onClick = onRequestJoin,
                enabled = !state.busy && state.wifiSsid.isNotBlank(),
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Join network") }
            state.wifiAck?.let { ack ->
                Text(
                    "ACK: $ack",
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                )
            }
            Text(
                "No ACK but the AP disappears? The base probably joined anyway. " +
                    "Reconnect the phone to the home Wi-Fi and check the router " +
                    "or the daemon Resync button.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

private fun securityLabel(value: Int): String = when (value) {
    0 -> "Open"
    3 -> "WPA2"
    4 -> "WPA3"
    else -> "sec $value"
}

private fun encryptionLabel(value: Int): String = when (value) {
    0 -> "None"
    3 -> "TKIP"
    4 -> "AES"
    else -> "enc $value"
}

@Composable
private fun WarningCard() {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.secondaryContainer,
        ),
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text("Recovery tools", style = MaterialTheme.typography.titleMedium)
            Text(
                "These actions talk directly to the base, not through the daemon. " +
                    "Use them only while the phone is on the base AP.",
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

private fun formatSize(bytes: Long): String = when {
    bytes >= 1024L * 1024L ->
        String.format(Locale.US, "%.1f MiB", bytes / (1024.0 * 1024.0))
    bytes >= 1024L -> String.format(Locale.US, "%.1f KiB", bytes / 1024.0)
    else -> "$bytes B"
}
