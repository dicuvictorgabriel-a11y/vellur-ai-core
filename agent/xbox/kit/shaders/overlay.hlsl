// NOVA Xbox Kit 2D overlay (text and panels in a virtual 1920×1080 space). Shader Model 4.0.
cbuffer OverlayCB : register(b0) {
  float4 screen;   // x = 2 / 1920, y = 2 / 1080
};
Texture2D atlas : register(t0);
SamplerState point_sampler : register(s0);

struct VIn { float2 pos : POSITION; float2 uv : TEXCOORD0; float4 col : COLOR0; };
struct VOut { float4 pos : SV_Position; float2 uv : TEXCOORD0; float4 col : COLOR0; };

VOut overlay_vs(VIn i) {
  VOut o;
  o.pos = float4(i.pos.x * screen.x - 1.0, 1.0 - i.pos.y * screen.y, 0.0, 1.0);
  o.uv = i.uv;
  o.col = i.col;
  return o;
}

float4 overlay_ps(VOut i) : SV_Target {
  float a = (i.uv.x < 0.0) ? 1.0 : atlas.Sample(point_sampler, i.uv).r;
  return float4(i.col.rgb, i.col.a * a);
}
