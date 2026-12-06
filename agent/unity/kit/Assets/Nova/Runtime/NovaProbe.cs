// Marks a game object whose state NOVA reports (docs/UNITY.md). Added by nova-unity; do not edit.
// Add it to the player, enemies and other key objects. Twice a second NovaLive sends each probe's position, velocity
// (with a Rigidbody) and what its components write through INovaState: Live Game shows it, feedback sent from the
// phone carries it, and nova-webcheck checks it for NaN. Browser evidence only: it says nothing about the console.
using System.Collections.Generic;
using UnityEngine;

namespace Nova
{
    /// <summary>Implement on any component of a probed object to add game-specific fields (health, speed, state…).</summary>
    public interface INovaState
    {
        void NovaState(NovaJson json);
    }

    [DisallowMultipleComponent]
    public sealed class NovaProbe : MonoBehaviour
    {
        [Tooltip("Name in NOVA's snapshots (defaults to the game object's name).")]
        public string probeName = "";

        static readonly List<NovaProbe> active = new List<NovaProbe>();
        static readonly List<INovaState> states = new List<INovaState>();

        public static IReadOnlyList<NovaProbe> Active => active;

        public string ProbeName => string.IsNullOrEmpty(probeName) ? gameObject.name : probeName;

        void OnEnable() { if (!active.Contains(this)) active.Add(this); }

        void OnDisable() { active.Remove(this); }

        /// <summary>Writes this probe's snapshot as a nested object.</summary>
        public void Write(NovaJson json)
        {
            json.Begin(ProbeName);
            json.Vec("position", transform.position);
            var body = GetComponent<Rigidbody>();
            if (body != null)
            {
                json.Vec("velocity", body.linearVelocity);
                json.Bool("sleeping", body.IsSleeping());
            }
            states.Clear();
            GetComponents(states);
            foreach (var s in states)
            {
                s.NovaState(json);
            }
            json.End();
        }
    }
}
