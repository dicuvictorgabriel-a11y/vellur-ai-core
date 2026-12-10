// Compare an imported landmark with the owner's immutable reference, in corresponding scene frames.
// Pass the project's own Three.js module. This module imports no engine and never mutates the scene.
export function comparePlacement(THREE, actual, reference, {actualFrame, referenceFrame, tolerance = 0.001} = {}) {
  function relativeMatrix(node, frame) {
    node.updateWorldMatrix(true, false);
    if (!frame) return node.matrixWorld.clone();
    frame.updateWorldMatrix(true, false);
    if (Math.abs(frame.matrixWorld.determinant()) < 1e-12) throw new Error('Singular comparison frame');
    return frame.matrixWorld.clone().invert().multiply(node.matrixWorld);
  }
  const a = relativeMatrix(actual, actualFrame);
  const b = relativeMatrix(reference, referenceFrame);
  // An origin plus three basis endpoints catches rotations, reflections, non-uniform scale and shear.
  const distances = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]].map(coords =>
    new THREE.Vector3(...coords).applyMatrix4(a).distanceTo(new THREE.Vector3(...coords).applyMatrix4(b)));
  return {ok: distances.every(d => d <= tolerance), originError: distances[0], axisErrors: distances.slice(1)};
}

// For a named sole, wheel or support anchor in a known pose. The ray can follow project gravity.
// Positive gap is floating, negative is penetration. A miss remains unknown on holes and overhangs.
export function supportContact(THREE, anchor, support, down, {reach, tolerance}) {
  if (!(reach > tolerance && tolerance >= 0) || !down.lengthSq()) throw new Error('Supply gravity and a contact tolerance');
  const foot = anchor.getWorldPosition(new THREE.Vector3());
  const direction = down.clone().normalize();
  support.updateWorldMatrix(true, true);
  const ray = new THREE.Raycaster(foot.clone().addScaledVector(direction, -reach), direction, 0, 2 * reach);
  const hit = ray.intersectObject(support, true)[0];
  if (!hit) return {state: 'unknown'};
  const gap = hit.distance - reach;
  return {state: Math.abs(gap) <= tolerance ? 'supported' : gap > 0 ? 'floating' : 'penetrating', gap};
}
