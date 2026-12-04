// NOVA Xbox Kit scene shaders (Shader Model 4.0, Direct3D 11 feature level 10_0 and up).
// Compiled on the console at start-up by the OS's D3DCompiler_47; validated at build time with glslang.
cbuffer FrameCB : register(b0) {
  row_major float4x4 view_proj;
  float4 cam_pos;       // xyz
  float4 cam_right;     // xyz = right * tan(fov_x / 2)
  float4 cam_up;        // xyz = up * tan(fov_y / 2)
  float4 cam_fwd;       // xyz
  float4 sun_dir;       // xyz, normalized, towards the sun
  float4 sun_color;
  float4 ambient;
  float4 sky_top;
  float4 sky_horizon;
  float4 fog;           // x = density, y = time
  float4 light_pos[4];  // w = range (0 = off)
  float4 light_color[4];
};

cbuffer ObjectCB : register(b1) {
  row_major float4x4 world;
  row_major float4x4 normal_mat;
  float4 base_color;    // rgb
  float4 params;        // x = metallic, y = emissive, z = grid
};

struct VSIn { float3 pos : POSITION; float3 nrm : NORMAL; };
struct PSIn { float4 pos : SV_Position; float3 wpos : TEXCOORD0; float3 nrm : TEXCOORD1; };

float3 sky_color(float3 d) {
  float up = saturate(d.y);
  float3 c = lerp(sky_horizon.rgb, sky_top.rgb, pow(up, 0.6));
  float sun = pow(saturate(dot(d, sun_dir.xyz)), 96.0);
  float glow = pow(saturate(dot(d, sun_dir.xyz)), 6.0) * 0.25;
  return c + sun_color.rgb * (sun * 4.0 + glow);
}

// What a chrome surface reflects: the sky above, the endless retro grid below.
float3 environment(float3 p, float3 d) {
  if (d.y < -0.02) {
    float t = -p.y / d.y;
    float2 q = p.xz + d.xz * t;
    float2 g = abs(frac(q * 0.5) - 0.5);
    float lines = 1.0 - smoothstep(0.0, 0.04, min(g.x, g.y));
    float3 ground = lerp(float3(0.02, 0.015, 0.05), sky_horizon.rgb * 1.6, lines);
    return lerp(ground, sky_horizon.rgb, saturate(t * 0.015));
  }
  return sky_color(d);
}

PSIn vs_main(VSIn v) {
  PSIn o;
  float4 w = mul(world, float4(v.pos, 1.0));
  o.wpos = w.xyz;
  o.nrm = mul((float3x3)normal_mat, v.nrm);
  o.pos = mul(view_proj, w);
  return o;
}

float4 ps_main(PSIn i) : SV_Target {
  float3 n = normalize(i.nrm);
  float3 v = normalize(cam_pos.xyz - i.wpos);
  float3 base = base_color.rgb;

  // Retro grid in world space, on the plane facing the normal.
  float3 an = abs(n);
  float2 uv = an.y > 0.5 ? i.wpos.xz : (an.x > an.z ? i.wpos.zy : i.wpos.xy);
  float2 g = abs(frac(uv) - 0.5);
  float grid_line = 1.0 - smoothstep(0.0, 0.03, min(g.x, g.y));
  base = lerp(base, sky_horizon.rgb * 1.8, grid_line * params.z);

  float ndl = saturate(dot(n, sun_dir.xyz));
  float3 lit = ambient.rgb + sun_color.rgb * ndl;
  float3 spec = sun_color.rgb * pow(saturate(dot(reflect(-sun_dir.xyz, n), v)), 48.0) * (0.15 + params.x);
  for (int k = 0; k < 4; k++) {
    if (light_pos[k].w > 0.0) {
      float3 l = light_pos[k].xyz - i.wpos;
      float dist = length(l);
      l = l / max(dist, 0.001);
      float att = saturate(1.0 - dist / light_pos[k].w);
      att = att * att;
      lit += light_color[k].rgb * saturate(dot(n, l)) * att;
      spec += light_color[k].rgb * pow(saturate(dot(reflect(-l, n), v)), 32.0) * att * (0.2 + params.x);
    }
  }

  float3 r = reflect(-v, n);
  float fres = pow(1.0 - saturate(dot(n, v)), 5.0);
  float3 refl = environment(i.wpos, r);
  float m = params.x;
  float3 col = lerp(base * lit, refl * lerp(float3(1.0, 1.0, 1.0), base, 0.6), m);
  col += refl * fres * lerp(0.08, 0.6, m) + spec;
  col += base_color.rgb * params.y;

  float dist_cam = length(cam_pos.xyz - i.wpos);
  float f = 1.0 - exp(-dist_cam * fog.x);
  col = lerp(col, sky_color(-v), saturate(f));
  return float4(col, 1.0);
}

// Full-screen sky (one triangle, no vertex buffer).
struct SkyOut { float4 pos : SV_Position; float2 ndc : TEXCOORD0; };

SkyOut sky_vs(uint id : SV_VertexID) {
  SkyOut o;
  float2 p = float2((id == 2) ? 3.0 : -1.0, (id == 1) ? 3.0 : -1.0);
  o.pos = float4(p, 1.0, 1.0);
  o.ndc = p;
  return o;
}

float4 sky_ps(SkyOut i) : SV_Target {
  float3 d = normalize(cam_fwd.xyz + cam_right.xyz * i.ndc.x + cam_up.xyz * i.ndc.y);
  return float4(sky_color(d), 1.0);
}
