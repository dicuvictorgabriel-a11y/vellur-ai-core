using UnityEngine;

namespace Game
{
    /// <summary>Follows the target from behind and above, smoothed.</summary>
    public sealed class FollowCamera : MonoBehaviour
    {
        public Transform target;
        public Vector3 offset = new Vector3(0f, 9f, -11f);
        public float smoothing = 6f;

        void LateUpdate()
        {
            if (target == null) return;
            transform.position = Vector3.Lerp(transform.position, target.position + offset, 1f - Mathf.Exp(-smoothing * Time.deltaTime));
            transform.LookAt(target.position + Vector3.up * 0.5f);
        }
    }
}
