package io.homeassistant.companion.android.loading

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.res.vectorResource
import androidx.compose.ui.unit.dp
import io.homeassistant.companion.android.R
import io.homeassistant.companion.android.common.R as commonR

/**
 * Our logo, slowly fading in and out, at the size and place where Android shows it while the app
 * starts.
 *
 * Power Pilot has its own file here. The official one shows the logo of the Open Home Foundation
 * when [showBrand] is true, and draws dots that only fit the logo of Home Assistant.
 */
@Suppress("UNUSED_PARAMETER")
@Composable
fun LoadingScreen(modifier: Modifier = Modifier, showBrand: Boolean = false) {
    val fading = rememberInfiniteTransition(label = "logo").animateFloat(
        initialValue = 1f,
        targetValue = 0.45f,
        animationSpec = infiniteRepeatable(tween(durationMillis = 800), RepeatMode.Reverse),
        label = "logo",
    )
    Box(contentAlignment = Alignment.Center, modifier = modifier.fillMaxSize()) {
        Image(
            imageVector = ImageVector.vectorResource(R.drawable.app_icon_launch),
            contentDescription = stringResource(commonR.string.loading_content_description),
            modifier = Modifier
                .size(112.dp)
                .graphicsLayer { alpha = fading.value },
        )
    }
}
