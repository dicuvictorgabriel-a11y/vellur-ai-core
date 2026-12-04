/* NOVA native extension for Godot 3 (GDNative C API, core 1.0 + NativeScript 1.0).
 *
 * The same source builds as a Linux .so (headless tests on the server) and as an Xbox UWP .dll with NOVA's
 * llvm-mingw toolchain (x86_64-w64-mingw32uwp, AppContainer). Godot's UWP export copies it into the package and loads
 * it with LoadPackagedLibrary. It is the path for performance-critical C/C++ code (e.g. a soft-body solver) that GDScript
 * cannot run fast enough; games keep scenes, assets, audio and input in Godot.
 *
 * Class NovaNative (Reference):
 *   info() -> String                                   build facts, shown by the diagnostics overlay
 *   deform(vertices: PoolVector3Array, point: Vector3, direction: Vector3, radius: float, depth: float)
 *          -> PoolVector3Array                         dents a mesh around an impact point (smooth falloff)
 *   relax(vertices: PoolVector3Array, rest: PoolVector3Array, amount: float) -> PoolVector3Array
 *                                                      moves vertices back towards their rest shape (repairs)
 *   normals(vertices: PoolVector3Array, indices: PoolIntArray) -> PoolVector3Array
 *                                                      area-weighted vertex normals of a triangle list (after a dent)
 *   damage(vertices: PoolVector3Array, rest: PoolVector3Array) -> float
 *                                                      mean displacement from the rest shape, in metres
 *
 * The game keeps a GDScript implementation of the same functions (scripts/deformer.gd) and its diagnostics overlay says
 * which one runs, so a library that fails to load on the console is visible, never hidden.
 */
#include <gdnative_api_struct.gen.h>
#include <math.h>
#include <string.h>

static const godot_gdnative_core_api_struct *api = NULL;
static const godot_gdnative_ext_nativescript_api_struct *ns = NULL;

#define NOVA_NATIVE_VERSION "1.0.0"

void GDN_EXPORT godot_gdnative_init(godot_gdnative_init_options *o) {
	api = o->api_struct;
	for (unsigned i = 0; i < api->num_extensions; i++) {
		if (api->extensions[i]->type == GDNATIVE_EXT_NATIVESCRIPT) {
			ns = (const godot_gdnative_ext_nativescript_api_struct *)api->extensions[i];
		}
	}
}

void GDN_EXPORT godot_gdnative_terminate(godot_gdnative_terminate_options *o) {
	(void)o;
	api = NULL;
	ns = NULL;
}

static void *nova_ctor(godot_object *instance, void *method_data) {
	(void)instance;
	(void)method_data;
	return NULL;
}

static void nova_dtor(godot_object *instance, void *method_data, void *user_data) {
	(void)instance;
	(void)method_data;
	(void)user_data;
}

static godot_variant nil(void) {
	godot_variant r;
	api->godot_variant_new_nil(&r);
	return r;
}

static godot_variant nova_info(godot_object *self, void *md, void *ud, int argc, godot_variant **argv) {
	(void)self;
	(void)md;
	(void)ud;
	(void)argc;
	(void)argv;
	const char *text = "nova_native " NOVA_NATIVE_VERSION " (" __VERSION__
#if defined(_WIN32) && defined(__MINGW64__)
					   ", x86_64-w64-mingw32uwp"
#elif defined(__linux__)
					   ", linux"
#endif
					   ")";
	godot_string s = api->godot_string_chars_to_utf8(text);
	godot_variant r;
	api->godot_variant_new_string(&r, &s);
	api->godot_string_destroy(&s);
	return r;
}

/* Vector3 is three floats in Godot 3 (real_t = float in official builds). */
typedef struct { float x, y, z; } v3;

static v3 as_v3(godot_variant *v) {
	godot_vector3 g = api->godot_variant_as_vector3(v);
	v3 r;
	memcpy(&r, &g, sizeof r);
	return r;
}

static godot_variant nova_deform(godot_object *self, void *md, void *ud, int argc, godot_variant **argv) {
	(void)self;
	(void)md;
	(void)ud;
	if (argc < 5) {
		return nil();
	}
	godot_pool_vector3_array in = api->godot_variant_as_pool_vector3_array(argv[0]);
	v3 p = as_v3(argv[1]), d = as_v3(argv[2]);
	float radius = (float)api->godot_variant_as_real(argv[3]), depth = (float)api->godot_variant_as_real(argv[4]);
	godot_pool_vector3_array out;
	api->godot_pool_vector3_array_new_copy(&out, &in);
	godot_int n = api->godot_pool_vector3_array_size(&out);
	float len = sqrtf(d.x * d.x + d.y * d.y + d.z * d.z);
	if (n > 0 && radius > 0.0f && len > 0.0f) {
		d.x /= len, d.y /= len, d.z /= len;
		godot_pool_vector3_array_write_access *w = api->godot_pool_vector3_array_write(&out);
		v3 *vs = (v3 *)api->godot_pool_vector3_array_write_access_ptr(w);
		for (godot_int i = 0; i < n; i++) {
			float dx = vs[i].x - p.x, dy = vs[i].y - p.y, dz = vs[i].z - p.z;
			float dist = sqrtf(dx * dx + dy * dy + dz * dz);
			if (dist < radius) {
				float f = 1.0f - dist / radius;
				float k = depth * f * f;
				vs[i].x += d.x * k, vs[i].y += d.y * k, vs[i].z += d.z * k;
			}
		}
		api->godot_pool_vector3_array_write_access_destroy(w);
	}
	godot_variant r;
	api->godot_variant_new_pool_vector3_array(&r, &out);
	api->godot_pool_vector3_array_destroy(&out);
	api->godot_pool_vector3_array_destroy(&in);
	return r;
}

static godot_variant nova_relax(godot_object *self, void *md, void *ud, int argc, godot_variant **argv) {
	(void)self;
	(void)md;
	(void)ud;
	if (argc < 3) {
		return nil();
	}
	godot_pool_vector3_array cur = api->godot_variant_as_pool_vector3_array(argv[0]);
	godot_pool_vector3_array rest = api->godot_variant_as_pool_vector3_array(argv[1]);
	float a = (float)api->godot_variant_as_real(argv[2]);
	if (a < 0.0f) a = 0.0f;
	if (a > 1.0f) a = 1.0f;
	godot_pool_vector3_array out;
	api->godot_pool_vector3_array_new_copy(&out, &cur);
	godot_int n = api->godot_pool_vector3_array_size(&out);
	if (n == api->godot_pool_vector3_array_size(&rest) && n > 0) {
		godot_pool_vector3_array_write_access *w = api->godot_pool_vector3_array_write(&out);
		godot_pool_vector3_array_read_access *r = api->godot_pool_vector3_array_read(&rest);
		v3 *vs = (v3 *)api->godot_pool_vector3_array_write_access_ptr(w);
		const v3 *rs = (const v3 *)api->godot_pool_vector3_array_read_access_ptr(r);
		for (godot_int i = 0; i < n; i++) {
			vs[i].x += (rs[i].x - vs[i].x) * a;
			vs[i].y += (rs[i].y - vs[i].y) * a;
			vs[i].z += (rs[i].z - vs[i].z) * a;
		}
		api->godot_pool_vector3_array_read_access_destroy(r);
		api->godot_pool_vector3_array_write_access_destroy(w);
	}
	godot_variant v;
	api->godot_variant_new_pool_vector3_array(&v, &out);
	api->godot_pool_vector3_array_destroy(&out);
	api->godot_pool_vector3_array_destroy(&cur);
	api->godot_pool_vector3_array_destroy(&rest);
	return v;
}

static godot_variant nova_normals(godot_object *self, void *md, void *ud, int argc, godot_variant **argv) {
	(void)self;
	(void)md;
	(void)ud;
	if (argc < 2) {
		return nil();
	}
	godot_pool_vector3_array vin = api->godot_variant_as_pool_vector3_array(argv[0]);
	godot_pool_int_array iin = api->godot_variant_as_pool_int_array(argv[1]);
	godot_int n = api->godot_pool_vector3_array_size(&vin), ni = api->godot_pool_int_array_size(&iin);
	godot_pool_vector3_array out;
	api->godot_pool_vector3_array_new(&out);
	api->godot_pool_vector3_array_resize(&out, n);
	godot_pool_vector3_array_write_access *w = api->godot_pool_vector3_array_write(&out);
	godot_pool_vector3_array_read_access *r = api->godot_pool_vector3_array_read(&vin);
	godot_pool_int_array_read_access *ri = api->godot_pool_int_array_read(&iin);
	v3 *ns = (v3 *)api->godot_pool_vector3_array_write_access_ptr(w);
	const v3 *vs = (const v3 *)api->godot_pool_vector3_array_read_access_ptr(r);
	const godot_int *ix = api->godot_pool_int_array_read_access_ptr(ri);
	memset(ns, 0, sizeof(v3) * (size_t)n);
	for (godot_int t = 0; t + 2 < ni; t += 3) {
		godot_int a = ix[t], b = ix[t + 1], c = ix[t + 2];
		if (a < 0 || b < 0 || c < 0 || a >= n || b >= n || c >= n) {
			continue;
		}
		float ux = vs[b].x - vs[a].x, uy = vs[b].y - vs[a].y, uz = vs[b].z - vs[a].z;
		float wx = vs[c].x - vs[a].x, wy = vs[c].y - vs[a].y, wz = vs[c].z - vs[a].z;
		/* Godot's front faces are clockwise: the outward normal is (c - a) x (b - a). */
		float nx = wy * uz - wz * uy, ny = wz * ux - wx * uz, nz = wx * uy - wy * ux;
		godot_int k[3] = {a, b, c};
		for (int j = 0; j < 3; j++) {
			ns[k[j]].x += nx, ns[k[j]].y += ny, ns[k[j]].z += nz;
		}
	}
	for (godot_int i = 0; i < n; i++) {
		float l = sqrtf(ns[i].x * ns[i].x + ns[i].y * ns[i].y + ns[i].z * ns[i].z);
		if (l > 1e-12f) {
			ns[i].x /= l, ns[i].y /= l, ns[i].z /= l;
		} else {
			ns[i].x = 0.0f, ns[i].y = 1.0f, ns[i].z = 0.0f;
		}
	}
	api->godot_pool_int_array_read_access_destroy(ri);
	api->godot_pool_vector3_array_read_access_destroy(r);
	api->godot_pool_vector3_array_write_access_destroy(w);
	godot_variant v;
	api->godot_variant_new_pool_vector3_array(&v, &out);
	api->godot_pool_vector3_array_destroy(&out);
	api->godot_pool_vector3_array_destroy(&vin);
	api->godot_pool_int_array_destroy(&iin);
	return v;
}

static godot_variant nova_damage(godot_object *self, void *md, void *ud, int argc, godot_variant **argv) {
	(void)self;
	(void)md;
	(void)ud;
	godot_variant v;
	if (argc < 2) {
		return nil();
	}
	godot_pool_vector3_array cur = api->godot_variant_as_pool_vector3_array(argv[0]);
	godot_pool_vector3_array rest = api->godot_variant_as_pool_vector3_array(argv[1]);
	godot_int n = api->godot_pool_vector3_array_size(&cur);
	double sum = 0.0;
	if (n > 0 && n == api->godot_pool_vector3_array_size(&rest)) {
		godot_pool_vector3_array_read_access *a = api->godot_pool_vector3_array_read(&cur);
		godot_pool_vector3_array_read_access *b = api->godot_pool_vector3_array_read(&rest);
		const v3 *x = (const v3 *)api->godot_pool_vector3_array_read_access_ptr(a);
		const v3 *y = (const v3 *)api->godot_pool_vector3_array_read_access_ptr(b);
		for (godot_int i = 0; i < n; i++) {
			float dx = x[i].x - y[i].x, dy = x[i].y - y[i].y, dz = x[i].z - y[i].z;
			sum += sqrt((double)(dx * dx + dy * dy + dz * dz));
		}
		sum /= (double)n;
		api->godot_pool_vector3_array_read_access_destroy(b);
		api->godot_pool_vector3_array_read_access_destroy(a);
	}
	api->godot_pool_vector3_array_destroy(&cur);
	api->godot_pool_vector3_array_destroy(&rest);
	api->godot_variant_new_real(&v, sum);
	return v;
}

void GDN_EXPORT godot_nativescript_init(void *handle) {
	godot_instance_create_func create = {nova_ctor, NULL, NULL};
	godot_instance_destroy_func destroy = {nova_dtor, NULL, NULL};
	ns->godot_nativescript_register_class(handle, "NovaNative", "Reference", create, destroy);
	godot_method_attributes attr = {GODOT_METHOD_RPC_MODE_DISABLED};
	godot_instance_method m = {NULL, NULL, NULL};
	m.method = nova_info;
	ns->godot_nativescript_register_method(handle, "NovaNative", "info", attr, m);
	m.method = nova_deform;
	ns->godot_nativescript_register_method(handle, "NovaNative", "deform", attr, m);
	m.method = nova_relax;
	ns->godot_nativescript_register_method(handle, "NovaNative", "relax", attr, m);
	m.method = nova_normals;
	ns->godot_nativescript_register_method(handle, "NovaNative", "normals", attr, m);
	m.method = nova_damage;
	ns->godot_nativescript_register_method(handle, "NovaNative", "damage", attr, m);
}
