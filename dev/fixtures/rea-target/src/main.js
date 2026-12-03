import { materialStyle, PRESETS } from "./material.js";
const swatch = document.getElementById("swatch");
const rough = document.getElementById("roughness");
const metal = document.getElementById("metalness");
function render() {
  Object.assign(swatch.style, materialStyle(Number(rough.value) / 100, Number(metal.value) / 100));
  document.title = `Material ${rough.value}/${metal.value}`;
}
document.getElementById("presets").addEventListener("change", (e) => {
  const [r, m] = PRESETS[e.target.value];
  rough.value = String(r * 100); metal.value = String(m * 100); render();
});
rough.addEventListener("input", render);
metal.addEventListener("input", render);
render();
