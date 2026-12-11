package com.intelsensorkit.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import com.intelsensorkit.app.ui.AppScreen
import com.intelsensorkit.app.ui.IntelSensorKitTheme
import com.intelsensorkit.app.ui.KitViewModel

class MainActivity : ComponentActivity() {
    private val viewModel: KitViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            IntelSensorKitTheme {
                AppScreen(viewModel)
            }
        }
    }
}
