#include <metal_stdlib>
#include <SwiftUI/SwiftUI_Metal.h>
using namespace metal;

// One pass of a progressive Gaussian blur, used twice (horizontal, then vertical).
//
// `position` is the pixel's location in the view's own coordinates (points) and
// `top` is the view's top edge on screen, so `top + position.y` is the pixel's
// height on screen. Below `sharpBelow` nothing changes; the radius eases up to
// `maxRadius` at `fullAbove`. On the second pass, content also fades out as it
// approaches `fadeAbove` (the status bar).
[[ stitchable ]] half4 progressiveBlur(float2 position, SwiftUI::Layer layer,
                                       float top, float sharpBelow, float fullAbove,
                                       float maxRadius, float2 direction,
                                       float fadeAbove, float applyFade) {
    float screenY = top + position.y;
    float t = saturate((sharpBelow - screenY) / max(sharpBelow - fullAbove, 1.0));
    float radius = maxRadius * t * t * (3.0 - 2.0 * t);

    half4 color;
    if (radius < 0.5) {
        color = layer.sample(position);
    } else {
        const int taps = 8;
        float sigma = radius * 0.5;
        half4 sum = half4(0.0);
        float total = 0.0;
        for (int i = -taps; i <= taps; i++) {
            float offset = radius * float(i) / float(taps);
            float weight = exp(-0.5 * offset * offset / (sigma * sigma));
            sum += layer.sample(position + direction * offset) * half(weight);
            total += weight;
        }
        color = sum / half(total);
    }

    if (applyFade > 0.5) {
        float a = saturate((screenY - fadeAbove) / 42.0);
        color *= half(a * a * (3.0 - 2.0 * a));
    }
    return color;
}
