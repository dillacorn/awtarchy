// Awtarchy vibrance, equivalent to the Hyprland shader strength.
vec4 screen(vec2 uv) {
    vec4 color = umbriel_sample(uv);
    float luma = dot(color.rgb, vec3(0.2126, 0.7152, 0.0722));
    float saturation = length(color.rgb - vec3(luma));
    float vibrance = 0.15 * (1.0 - saturation);
    return vec4(mix(vec3(luma), color.rgb, 1.0 + vibrance), color.a);
}
