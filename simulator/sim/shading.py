"""
Sun lighting with real-time shadows, sky ambient light and distance haze.

The sun is one Panda3D DirectionalLight whose shadow map covers ~170 m
around the player's car and follows it, so shadows stay sharp everywhere
while the cost stays low (one 2048x2048 depth render per frame).
"""
import math

from ursina.shader import Shader
from panda3d.core import DirectionalLight as PDirectionalLight, Vec3 as PVec3

SUN_DIR = (-0.42, -0.78, 0.46)     # direction the sunlight travels (world, y up)
SHADOW_AREA = 170.0                # metres covered by the shadow map
SHADOW_RES = 2048

sun_shader = Shader(name='sun_shadow_shader', language=Shader.GLSL, vertex='''
#version 150
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat4 p3d_ModelMatrix;
uniform struct p3d_LightSourceParameters {
    vec4 color;
    vec4 position;
    sampler2DShadow shadowMap;
    mat4 shadowViewMatrix;
} p3d_LightSource[1];
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec4 p3d_Color;
in vec2 p3d_MultiTexCoord0;
out vec2 uv;
out vec3 n;
out vec4 vcol;
out float dist;
out vec4 shadow_coord;
void main() {
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
    uv = p3d_MultiTexCoord0;
    n = normalize(mat3(p3d_ModelMatrix) * p3d_Normal);
    vcol = p3d_Color;
    vec4 view_pos = p3d_ModelViewMatrix * p3d_Vertex;
    dist = length(view_pos.xyz);
    shadow_coord = p3d_LightSource[0].shadowViewMatrix * view_pos;
}
''', fragment='''
#version 150
uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
uniform vec3 sun_dir;
uniform float shadows_on;
uniform struct p3d_LightSourceParameters {
    vec4 color;
    vec4 position;
    sampler2DShadow shadowMap;
    mat4 shadowViewMatrix;
} p3d_LightSource[1];
in vec2 uv;
in vec3 n;
in vec4 vcol;
in float dist;
in vec4 shadow_coord;
out vec4 fragColor;
void main() {
    vec3 N = normalize(n);
    vec3 L = normalize(-sun_dir);
    float ndl = max(dot(N, L), 0.0);
    // soft shadow lookup (3x3 PCF), fades out at the edge of the shadow area
    float lit = 1.0;
    if (shadows_on > 0.5 && ndl > 0.0) {
        vec4 sc = shadow_coord;
        sc.z -= 0.0008 * sc.w;
        vec2 edge = abs(sc.xy / sc.w - 0.5);
        if (max(edge.x, edge.y) < 0.49) {
            float s = 0.0;
            float texel = 1.0 / 2048.0;
            for (int x = -1; x <= 1; x++)
                for (int y = -1; y <= 1; y++)
                    s += textureProj(p3d_LightSource[0].shadowMap, sc + vec4(x * texel * sc.w, y * texel * sc.w, 0, 0));
            lit = s / 9.0;
            float fade = smoothstep(0.40, 0.49, max(edge.x, edge.y));
            lit = mix(lit, 1.0, fade);
        }
    }
    // sky light from above, a little bounce light from the ground, warm sun
    float sky = 0.42 + 0.18 * N.y;
    vec3 ambient = vec3(0.60, 0.63, 0.68) * sky + vec3(0.10, 0.09, 0.07);
    vec3 sun = vec3(1.0, 0.95, 0.85) * 0.78 * ndl * lit;
    vec4 base = texture(p3d_Texture0, uv) * p3d_ColorScale * vcol;
    vec3 c = base.rgb * (ambient + sun);
    // aerial perspective haze
    float fog = clamp((dist - 180.0) / 1100.0, 0.0, 0.55);
    c = mix(c, vec3(0.70, 0.79, 0.88), fog);
    fragColor = vec4(c, base.a);
}
''', default_input={'sun_dir': SUN_DIR, 'shadows_on': 1.0})


class Sun:
    """The shadow-casting sun. Call follow(x, z) every frame."""
    def __init__(self, render, shadows=True):
        light = PDirectionalLight('sun')
        light.setColor((1, 1, 1, 1))
        self.np = render.attachNewNode(light)
        d = PVec3(*SUN_DIR)
        d.normalize()
        self.dir = d
        self.shadows = shadows
        if shadows:
            light.setShadowCaster(True, SHADOW_RES, SHADOW_RES)
            lens = light.getLens()
            lens.setFilmSize(SHADOW_AREA, SHADOW_AREA)
            lens.setNearFar(1, 400)
        render.setLight(self.np)
        self.np.lookAt(d)          # node -Y.. lookAt aims the light's forward axis along d
        self.texel = SHADOW_AREA / SHADOW_RES

    def follow(self, x, z):
        # keep the light 200 m "up-sun" from the car; snap to texels to stop shimmering
        t = self.texel
        x, z = round(x / t) * t, round(z / t) * t
        d = self.dir
        self.np.setPos(x - d.x * 200, -d.y * 200, z - d.z * 200)
        self.np.lookAt(x, 0, z)

    def destroy(self, render):
        render.clearLight(self.np)
        self.np.removeNode()
