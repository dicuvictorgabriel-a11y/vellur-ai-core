using UnityEngine;

namespace Game
{
    /// <summary>A spinning cube that adds a point when the player touches it.</summary>
    public sealed class Pickup : MonoBehaviour
    {
        void Update()
        {
            transform.Rotate(0f, 90f * Time.deltaTime, 0f, Space.World);
        }

        void OnTriggerEnter(Collider other)
        {
            var player = other.GetComponent<PlayerBall>();
            if (player == null) return;
            player.Collect();
            gameObject.SetActive(false);
        }
    }
}
