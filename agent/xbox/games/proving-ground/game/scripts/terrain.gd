extends Spatial
# Procedural textured terrain: a height field with hills around a flat proving ground, built as one indexed mesh with
# vertex colours (grass, dirt, rock by slope and height), a tiled noise texture for detail and a trimesh collider.

const SIZE := 320.0
const STEP := 2.5
const FLAT_X := 48.0
const FLAT_Z := 72.0
const BLEND := 28.0
const FLAT_DEPTH := 0.06    # the proving ground sits just below the track tiles (no z-fighting)

var mesh_instance: MeshInstance
var vertex_count := 0
var triangle_count := 0


static func height(x: float, z: float) -> float:
	var h := 6.0 * sin(x * 0.021) * cos(z * 0.017) + 3.0 * sin(x * 0.053 + 1.3) * sin(z * 0.047 + 0.4)
	h += 1.2 * sin(x * 0.13) * cos(z * 0.11)
	h += max(0.0, Vector2(x, z).length() - 115.0) * 0.22
	var dx: float = max(0.0, abs(x) - FLAT_X)
	var dz: float = max(0.0, abs(z) - FLAT_Z)
	var f := smoothstep(0.0, BLEND, Vector2(dx, dz).length())
	return h * f - FLAT_DEPTH * (1.0 - f)


static func colour(y: float, slope: float) -> Color:
	var grass := Color(0.34, 0.52, 0.22)
	var dirt := Color(0.55, 0.43, 0.30)
	var rock := Color(0.52, 0.50, 0.48)
	var c := grass.linear_interpolate(dirt, clamp((y - 6.0) / 10.0, 0.0, 1.0))
	return c.linear_interpolate(rock, clamp((slope - 0.25) * 3.0, 0.0, 1.0))


func build():
	var n := int(SIZE / STEP) + 1
	var half := SIZE * 0.5
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for iz in range(n):
		for ix in range(n):
			var x := -half + ix * STEP
			var z := -half + iz * STEP
			var y := height(x, z)
			var gx := height(x + 1.0, z) - height(x - 1.0, z)
			var gz := height(x, z + 1.0) - height(x, z - 1.0)
			var slope := Vector2(gx, gz).length() * 0.5
			st.add_color(colour(y, slope))
			st.add_uv(Vector2(x, z) / 6.0)
			st.add_vertex(Vector3(x, y, z))
	for iz in range(n - 1):
		for ix in range(n - 1):
			var a := iz * n + ix
			var b := a + 1
			var c := a + n
			var d := c + 1
			# clockwise when seen from above (Godot's front faces)
			st.add_index(a)
			st.add_index(b)
			st.add_index(c)
			st.add_index(b)
			st.add_index(d)
			st.add_index(c)
	st.generate_normals()
	var mesh := st.commit()
	vertex_count = n * n
	triangle_count = (n - 1) * (n - 1) * 2
	var mat := SpatialMaterial.new()
	mat.vertex_color_use_as_albedo = true
	mat.roughness = 0.95
	var noise := OpenSimplexNoise.new()
	noise.seed = 7
	noise.period = 24.0
	noise.octaves = 4
	var tex := NoiseTexture.new()
	tex.width = 512
	tex.height = 512
	tex.seamless = true
	tex.noise = noise
	mat.albedo_texture = tex
	mat.albedo_color = Color(1.25, 1.25, 1.25)
	mat.detail_enabled = false
	mesh.surface_set_material(0, mat)
	mesh_instance = MeshInstance.new()
	mesh_instance.name = "TerrainMesh"
	mesh_instance.mesh = mesh
	add_child(mesh_instance)
	var body := StaticBody.new()
	body.name = "TerrainBody"
	var shape := CollisionShape.new()
	shape.shape = mesh.create_trimesh_shape()
	body.add_child(shape)
	add_child(body)
