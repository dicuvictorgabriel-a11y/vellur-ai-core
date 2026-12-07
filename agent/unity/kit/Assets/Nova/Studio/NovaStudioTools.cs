// NOVA Game Studio edit tools inside the running game (docs/GAME-STUDIO.md). Added by nova-unity; do not edit.
// Exists only while Game Studio is open. Edit mode pauses the game (time scale 0), renders through a copy of the game's
// main camera (same render pipeline data and post-processing; game scripts stripped) that the owner orbits, pans and
// zooms with mouse or touch, selects objects with a click or tap (physics ray, else renderer bounds), and moves, rotates
// or scales the selection with Runtime Transform Handles (manaporkun, MIT, pinned in Packages/manifest.json). The
// optional in-game inspector is Runtime Inspector (yasirkula, MIT, pinned); only edits made through NOVA's panel are
// saved. Play mode restores the game's camera and time scale.
using System.Collections.Generic;
using RuntimeInspectorNamespace;
using TransformHandles;
using UnityEngine;
using UnityEngine.EventSystems;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

namespace Nova.Studio
{
    [DefaultExecutionOrder(1000)]
    public sealed class NovaStudioTools : MonoBehaviour
    {
        public const string InspectorResource = "NovaStudio/RuntimeInspector";
        const float TapPixels = 10f, TapSeconds = 0.45f;

        public static NovaStudioTools Current { get; private set; }

        public bool Editing { get; private set; }
        public GameObject Selected { get; private set; }
        public string Tool { get; private set; } = "move";

        Camera gameCamera, editCamera;
        readonly List<Behaviour> disabledCameras = new List<Behaviour>();
        Handle handle;
        bool handleBusy, localSpace;
        Dictionary<string, object> dragStart;
        Vector3 pivot;
        float distance = 10f, yaw, pitch = 20f;
        Vector2 downPos, lastPos;
        float downTime;
        bool pointerDown, dragging;
        float lastPinch;
        Vector2 lastMid;
        GameObject inspectorRoot;
        RuntimeInspector inspector;

        public static NovaStudioTools Ensure()
        {
            if (Current != null) return Current;
            var go = new GameObject("NovaStudioTools") { hideFlags = HideFlags.HideInHierarchy };
            DontDestroyOnLoad(go);
            Current = go.AddComponent<NovaStudioTools>();
            return Current;
        }

        public static void Shutdown()
        {
            if (Current == null) return;
            Current.SetEditing(false);
            Destroy(Current.gameObject);
            Current = null;
        }

        /// <summary>True for objects that belong to the edit tools (kept out of the hierarchy).</summary>
        public bool Owns(GameObject go)
        {
            if (go == gameObject || (editCamera != null && go == editCamera.gameObject) || (inspectorRoot != null && go.transform.IsChildOf(inspectorRoot.transform))) return true;
            return go.GetComponentInParent<Handle>() != null || go.GetComponent<TransformHandleManager>() != null;
        }

        public void SetEditing(bool on)
        {
            if (on == Editing) return;
            Editing = on;
            NovaStudioState.SetPaused(on);
            if (on)
            {
                gameCamera = Camera.main;
                editCamera = CloneCamera(gameCamera);
                disabledCameras.Clear();
                foreach (var cam in Camera.allCameras)
                {
                    if (cam == editCamera || !cam.enabled) continue;
                    cam.enabled = false;
                    disabledCameras.Add(cam);
                }
                if (gameCamera != null)
                {
                    pivot = gameCamera.transform.position + gameCamera.transform.forward * distance;
                    var e = gameCamera.transform.eulerAngles;
                    yaw = e.y;
                    pitch = e.x > 180 ? e.x - 360 : e.x;
                }
                ApplyOrbit();
                TransformHandleManager.Instance.MainCamera = editCamera;
                if (Selected != null) Attach(Selected);
            }
            else
            {
                Detach();
                ShowInspector(false);
                foreach (var b in disabledCameras) if (b != null) b.enabled = true;
                disabledCameras.Clear();
                if (editCamera != null) Destroy(editCamera.gameObject);
                editCamera = null;
                if (gameCamera != null && TransformHandleManager.Instance != null) TransformHandleManager.Instance.MainCamera = gameCamera;
            }
        }

        // A copy of the game camera keeps the render pipeline's per-camera data (URP post-processing, renderer index).
        // It is instantiated under an inactive parent so no game script on it ever wakes up, then stripped to the camera
        // and the render pipeline components.
        static Camera CloneCamera(Camera source)
        {
            if (source == null)
            {
                var plain = new GameObject("NovaStudioCamera").AddComponent<Camera>();
                plain.transform.position = new Vector3(0, 5, -10);
                return plain;
            }
            var holder = new GameObject("NovaStudioCameraHolder");
            holder.SetActive(false);
            var copy = Instantiate(source.gameObject, holder.transform);
            for (int i = copy.transform.childCount - 1; i >= 0; i--) DestroyImmediate(copy.transform.GetChild(i).gameObject);
            foreach (var c in copy.GetComponents<Component>())
            {
                if (c == null || c is Transform || c is Camera) continue;
                string n = c.GetType().Name;
                if (n == "UniversalAdditionalCameraData" || n == "HDAdditionalCameraData") continue;
                DestroyImmediate(c);
            }
            copy.name = "NovaStudioCamera";
            copy.transform.SetParent(null, true);
            Destroy(holder);
            copy.SetActive(true);
            var cam = copy.GetComponent<Camera>();
            cam.enabled = true;
            cam.farClipPlane = Mathf.Max(cam.farClipPlane, 2000f);
            return cam;
        }

        public Vector3 PlacementPoint()
        {
            return pivot;
        }

        public Dictionary<string, object> Select(GameObject go)
        {
            Detach();
            Selected = go;
            if (go != null && Editing) Attach(go);
            if (inspector != null && go != null) inspector.Inspect(go);
            return new Dictionary<string, object> { ["selected"] = go != null ? NovaIds.IdOf(go) : "" };
        }

        public void Focus(GameObject go)
        {
            var b = Bounds(go);
            pivot = b.center;
            distance = Mathf.Clamp(b.extents.magnitude * 2.5f, 2f, 500f);
            ApplyOrbit();
        }

        public void SetTool(string tool)
        {
            Tool = tool == "rotate" || tool == "scale" ? tool : "move";
            if (handle != null) handle.Type = HandleTypeFor(Tool);
        }

        public void SetSpace(bool local)
        {
            localSpace = local;
            if (handle != null) TransformHandleManager.Instance.ChangeHandleSpace(handle, local ? Space.Self : Space.World);
        }

        static HandleType HandleTypeFor(string tool) => tool == "rotate" ? HandleType.Rotation : tool == "scale" ? HandleType.Scale : HandleType.Position;

        void Attach(GameObject go)
        {
            if (TransformHandleManager.Instance == null) return;
            handle = TransformHandleManager.Instance.CreateHandle(go.transform);
            if (handle == null) return;
            handle.Type = HandleTypeFor(Tool);
            if (localSpace) TransformHandleManager.Instance.ChangeHandleSpace(handle, Space.Self);
            handle.OnInteractionStartEvent += OnDragStart;
            handle.OnInteractionEndEvent += OnDragEnd;
        }

        void Detach()
        {
            if (handle == null) return;
            handle.OnInteractionStartEvent -= OnDragStart;
            handle.OnInteractionEndEvent -= OnDragEnd;
            if (TransformHandleManager.Instance != null) TransformHandleManager.Instance.RemoveHandle(handle);
            handle = null;
            handleBusy = false;
        }

        void OnDragStart(Handle h)
        {
            handleBusy = true;
            if (Selected != null) dragStart = NovaStudioState.TransformOf(Selected.transform);
        }

        void OnDragEnd(Handle h)
        {
            handleBusy = false;
            if (Selected == null) return;
            NovaStudioBridge.Emit("transformed", new Dictionary<string, object>
            {
                ["id"] = NovaIds.IdOf(Selected),
                ["previous"] = dragStart,
                ["value"] = NovaStudioState.TransformOf(Selected.transform),
            });
        }

        public bool ShowInspector(bool show)
        {
            if (!show)
            {
                if (inspectorRoot != null) Destroy(inspectorRoot);
                inspectorRoot = null;
                inspector = null;
                return false;
            }
            if (inspectorRoot != null) return true;
            var prefab = Resources.Load<RuntimeInspector>(InspectorResource);
            if (prefab == null) return false;
            if (FindAnyObjectByType<EventSystem>() == null)
            {
#if ENABLE_INPUT_SYSTEM
                new GameObject("EventSystem", typeof(EventSystem), typeof(UnityEngine.InputSystem.UI.InputSystemUIInputModule));
#else
                new GameObject("EventSystem", typeof(EventSystem), typeof(StandaloneInputModule));
#endif
            }
            inspectorRoot = new GameObject("NovaStudioInspector", typeof(Canvas), typeof(UnityEngine.UI.CanvasScaler), typeof(UnityEngine.UI.GraphicRaycaster));
            DontDestroyOnLoad(inspectorRoot);
            var canvas = inspectorRoot.GetComponent<Canvas>();
            canvas.renderMode = RenderMode.ScreenSpaceOverlay;
            canvas.sortingOrder = 32000;
            inspector = Instantiate(prefab, canvas.transform, false);
            var rt = (RectTransform)inspector.transform;
            rt.anchorMin = new Vector2(0.68f, 0f);
            rt.anchorMax = Vector2.one;
            rt.offsetMin = rt.offsetMax = Vector2.zero;
            if (Selected != null) inspector.Inspect(Selected);
            return true;
        }

        void OnDestroy()
        {
            if (Current == this) Current = null;
        }

        // ── input: orbit / pan / zoom the edit camera, tap to select ─────────────────────────────────────────────
        void Update()
        {
            if (!Editing || editCamera == null) return;
            if (Selected == null && handle != null) Detach();
            int touches = TouchCount();
            if (touches >= 2) { TwoFingers(); pointerDown = false; return; }
            lastPinch = 0f;
            bool down = PointerHeld(out Vector2 pos, out bool secondary, out bool middle);
            float wheel = Wheel();
            if (Mathf.Abs(wheel) > 0.01f && !OverUI()) { distance = Mathf.Clamp(distance * (1f - wheel * 0.1f), 0.5f, 5000f); ApplyOrbit(); }
            if (down && !pointerDown)
            {
                pointerDown = true;
                dragging = false;
                downPos = lastPos = pos;
                downTime = Time.unscaledTime;
                return;
            }
            if (down && pointerDown)
            {
                Vector2 delta = pos - lastPos;
                lastPos = pos;
                if (!dragging && (pos - downPos).magnitude > TapPixels) dragging = true;
                if (dragging && !handleBusy && !OverUI())
                {
                    if (middle || (secondary && ShiftHeld())) Pan(delta);
                    else Orbit(delta);
                }
                return;
            }
            if (!down && pointerDown)
            {
                pointerDown = false;
                if (!dragging && !handleBusy && Time.unscaledTime - downTime < TapSeconds && !OverUI()) Pick(pos);
            }
        }

        void Orbit(Vector2 delta)
        {
            yaw += delta.x * 0.25f;
            pitch = Mathf.Clamp(pitch - delta.y * 0.25f, -89f, 89f);
            ApplyOrbit();
        }

        void Pan(Vector2 delta)
        {
            float scale = distance * 0.0015f;
            pivot -= editCamera.transform.right * delta.x * scale + editCamera.transform.up * delta.y * scale;
            ApplyOrbit();
        }

        void TwoFingers()
        {
            if (!TouchPair(out Vector2 a, out Vector2 b)) return;
            float pinch = (a - b).magnitude;
            Vector2 mid = (a + b) * 0.5f;
            if (lastPinch > 0f)
            {
                distance = Mathf.Clamp(distance * lastPinch / Mathf.Max(pinch, 1f), 0.5f, 5000f);
                Pan(mid - lastMid);
            }
            lastPinch = pinch;
            lastMid = mid;
        }

        void ApplyOrbit()
        {
            if (editCamera == null) return;
            var rot = Quaternion.Euler(pitch, yaw, 0f);
            editCamera.transform.SetPositionAndRotation(pivot - rot * Vector3.forward * distance, rot);
        }

        void Pick(Vector2 screen)
        {
            var ray = editCamera.ScreenPointToRay(screen);
            GameObject best = null;
            // Solid colliders first; visible objects whose collider is a trigger (pickups, zones with a mesh) or that
            // have no collider are found by their renderer bounds when they are nearer than the solid hit.
            float bestDist = float.MaxValue;
            if (Physics.Raycast(ray, out var hit, editCamera.farClipPlane, ~0, QueryTriggerInteraction.Ignore) && !Owns(hit.collider.gameObject))
            {
                best = hit.collider.gameObject;
                bestDist = hit.distance;
            }
            foreach (var r in FindObjectsByType<Renderer>(FindObjectsSortMode.None))
            {
                if (!r.enabled || !r.gameObject.activeInHierarchy || Owns(r.gameObject) || r is ParticleSystemRenderer) continue;
                if (r.bounds.size.magnitude >= 400f) continue;
                if (r.bounds.IntersectRay(ray, out float d) && d < bestDist - 0.01f) { bestDist = d; best = r.gameObject; }
            }
            Select(best);
            NovaStudioBridge.Emit("selected", new Dictionary<string, object> { ["id"] = best != null ? NovaIds.IdOf(best) : "" });
        }

        static Bounds Bounds(GameObject go)
        {
            var rs = go.GetComponentsInChildren<Renderer>();
            if (rs.Length == 0) return new Bounds(go.transform.position, Vector3.one);
            var b = rs[0].bounds;
            foreach (var r in rs) b.Encapsulate(r.bounds);
            return b;
        }

        static bool OverUI()
        {
            return EventSystem.current != null && EventSystem.current.IsPointerOverGameObject();
        }

        // Input: the Input System when the project uses it, else the Input Manager (NovaBuild enables both).
        static int TouchCount()
        {
#if ENABLE_INPUT_SYSTEM
            var ts = Touchscreen.current;
            if (ts == null) return 0;
            int n = 0;
            foreach (var t in ts.touches) if (t.press.isPressed) n++;
            return n;
#elif ENABLE_LEGACY_INPUT_MANAGER
            return Input.touchCount;
#else
            return 0;
#endif
        }

        static bool TouchPair(out Vector2 a, out Vector2 b)
        {
            a = b = default;
#if ENABLE_INPUT_SYSTEM
            var ts = Touchscreen.current;
            if (ts == null) return false;
            int n = 0;
            foreach (var t in ts.touches)
            {
                if (!t.press.isPressed) continue;
                if (n == 0) a = t.position.ReadValue(); else if (n == 1) b = t.position.ReadValue();
                n++;
            }
            return n >= 2;
#elif ENABLE_LEGACY_INPUT_MANAGER
            if (Input.touchCount < 2) return false;
            a = Input.GetTouch(0).position;
            b = Input.GetTouch(1).position;
            return true;
#else
            return false;
#endif
        }

        static bool PointerHeld(out Vector2 pos, out bool secondary, out bool middle)
        {
            pos = default;
            secondary = middle = false;
#if ENABLE_INPUT_SYSTEM
            var ts = Touchscreen.current;
            if (ts != null && ts.primaryTouch.press.isPressed) { pos = ts.primaryTouch.position.ReadValue(); return true; }
            var m = Mouse.current;
            if (m == null) return false;
            pos = m.position.ReadValue();
            secondary = m.rightButton.isPressed;
            middle = m.middleButton.isPressed;
            return m.leftButton.isPressed || secondary || middle;
#elif ENABLE_LEGACY_INPUT_MANAGER
            if (Input.touchCount > 0) { pos = Input.GetTouch(0).position; return true; }
            pos = Input.mousePosition;
            secondary = Input.GetMouseButton(1);
            middle = Input.GetMouseButton(2);
            return Input.GetMouseButton(0) || secondary || middle;
#else
            return false;
#endif
        }

        static float Wheel()
        {
#if ENABLE_INPUT_SYSTEM
            var m = Mouse.current;
            if (m == null) return 0f;
            // Unity 6's Input System reports about ±1 per wheel notch (uniform range); older settings report ±120.
            float y = m.scroll.ReadValue().y;
            if (Mathf.Abs(y) > 10f) y /= 120f;
            return Mathf.Clamp(y, -3f, 3f);
#elif ENABLE_LEGACY_INPUT_MANAGER
            return Input.mouseScrollDelta.y;
#else
            return 0f;
#endif
        }

        static bool ShiftHeld()
        {
#if ENABLE_INPUT_SYSTEM
            var k = Keyboard.current;
            return k != null && k.shiftKey.isPressed;
#elif ENABLE_LEGACY_INPUT_MANAGER
            return Input.GetKey(KeyCode.LeftShift) || Input.GetKey(KeyCode.RightShift);
#else
            return false;
#endif
        }
    }
}
