// The place on the job screen where a live microphone level meter belongs: under the mic ring
// while the technician can speak. It renders an empty reserved row today. The mic and voice
// work replaces the body of this component with the meter and nothing else in the screen changes.
export function MicLevelSlot({ listening }: { listening: boolean }) {
  return <div className="mic-level-slot" data-listening={listening} aria-hidden="true" />;
}
