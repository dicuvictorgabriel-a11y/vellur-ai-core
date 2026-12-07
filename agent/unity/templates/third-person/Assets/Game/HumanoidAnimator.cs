using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Animations;
using UnityEngine.Playables;

namespace Game
{
    /// <summary>
    /// Plays Humanoid clips by name with cross-fades (Playables API: no Animator Controller asset to hand-write).
    /// Clips come from every model under Resources/<see cref="ClipFolder"/> (Quaternius' Universal Animation Library:
    /// Idle_Loop, Walk_Loop, Jog_Fwd_Loop, Sprint_Loop, Jump_Start, Jump_Loop, Jump_Land, Punch_Jab, Punch_Cross, Roll,
    /// Hit_Chest, Death01, Sword_Attack, …). Any Humanoid character plays them (Mecanim retargeting).
    /// </summary>
    [RequireComponent(typeof(Animator))]
    public sealed class HumanoidAnimator : MonoBehaviour
    {
        public const string ClipFolder = "Models/Characters/Humanoid";

        static AnimationClip[] library;

        PlayableGraph graph;
        AnimationMixerPlayable mixer;
        readonly Dictionary<string, int> index = new Dictionary<string, int>();
        readonly List<AnimationClip> clips = new List<AnimationClip>();
        readonly List<AnimationClipPlayable> playables = new List<AnimationClipPlayable>();
        float[] weights = new float[0];
        int current = -1;
        float fade = 0.15f;

        /// <summary>Name of the clip playing now ("" when none).</summary>
        public string Current => current >= 0 ? clips[current].name : "";
        /// <summary>Number of clips found (0: the character model or its clips were not imported).</summary>
        public int ClipCount => clips.Count;
        /// <summary>True once a one-shot clip started with <see cref="Play"/> has reached its end.</summary>
        public bool Finished => current >= 0 && !clips[current].isLooping && playables[current].GetTime() >= clips[current].length;

        public static AnimationClip[] Library()
        {
            if (library == null)
            {
                var all = Resources.LoadAll<AnimationClip>(ClipFolder);
                var keep = new List<AnimationClip>();
                foreach (var c in all)
                    if (c != null && !c.name.StartsWith("__preview__")) keep.Add(c);
                library = keep.ToArray();
            }
            return library;
        }

        void Awake()
        {
            var animator = GetComponent<Animator>();
            animator.applyRootMotion = false;
            animator.cullingMode = AnimatorCullingMode.AlwaysAnimate;
            graph = PlayableGraph.Create(name + " animation");
            graph.SetTimeUpdateMode(DirectorUpdateMode.GameTime);
            var lib = Library();
            mixer = AnimationMixerPlayable.Create(graph, lib.Length);
            for (int i = 0; i < lib.Length; i++)
            {
                var p = AnimationClipPlayable.Create(graph, lib[i]);
                graph.Connect(p, 0, mixer, i);
                mixer.SetInputWeight(i, 0f);
                clips.Add(lib[i]);
                playables.Add(p);
                index[Key(lib[i].name)] = i;
            }
            weights = new float[lib.Length];
            var output = AnimationPlayableOutput.Create(graph, "Animation", animator);
            output.SetSourcePlayable(mixer);
            graph.Play();
        }

        static string Key(string clip)
        {
            int bar = clip.LastIndexOf('|');
            return (bar >= 0 ? clip.Substring(bar + 1) : clip).ToLowerInvariant();
        }

        /// <summary>Index of the first clip whose name matches one of the candidates (exact, then "contains").</summary>
        public int Find(params string[] names)
        {
            foreach (var n in names)
                if (index.TryGetValue(n.ToLowerInvariant(), out int i)) return i;
            foreach (var n in names)
            {
                string low = n.ToLowerInvariant();
                foreach (var kv in index)
                    if (kv.Key.Contains(low)) return kv.Value;
            }
            return -1;
        }

        public bool Has(params string[] names) => Find(names) >= 0;

        /// <summary>Cross-fades to the first clip found. Loops keep their time when already playing; one-shots restart
        /// when <paramref name="restart"/> is true. Returns false when no candidate exists.</summary>
        public bool Play(float fadeSeconds, bool restart, params string[] names)
        {
            int i = Find(names);
            if (i < 0) return false;
            if (i == current && !restart) return true;
            if (restart || !clips[i].isLooping) playables[i].SetTime(0);
            playables[i].SetSpeed(1);
            current = i;
            fade = Mathf.Max(0.01f, fadeSeconds);
            return true;
        }

        /// <summary>Playback speed of the current clip (match the walk cycle to the movement speed).</summary>
        public void SetSpeed(float speed)
        {
            if (current >= 0) playables[current].SetSpeed(speed);
        }

        void Update()
        {
            if (!graph.IsValid()) return;
            float step = Time.deltaTime / fade;
            for (int i = 0; i < weights.Length; i++)
            {
                weights[i] = Mathf.MoveTowards(weights[i], i == current ? 1f : 0f, step);
                mixer.SetInputWeight(i, weights[i]);
            }
        }

        void OnDestroy()
        {
            if (graph.IsValid()) graph.Destroy();
        }
    }
}
