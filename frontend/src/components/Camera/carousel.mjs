// Which carousel slide to show after the camera list changed (added,
// deleted, reloaded with a new online state): the same camera if it is still
// there, otherwise the same place, clamped to the new end.
export function keepSelection(oldList, newList, oldIndex) {
  if (!newList.length) return 0;
  const selected = oldList[oldIndex];
  if (selected) {
    const i = newList.findIndex((c) => c.CameraID === selected.CameraID);
    if (i >= 0) return i;
  }
  return Math.min(Math.max(oldIndex, 0), newList.length - 1);
}
