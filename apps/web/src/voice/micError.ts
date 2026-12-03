// Why the microphone could not be used, in the few kinds a technician can act on.
//   permission: the browser or the phone settings block it
//   insecure:   the page was opened over plain http on a network address, where browsers
//               hide the microphone entirely (only https and localhost may use it)
//   no_mic:     no input device, or another app holds it
//   mic_lost:   it worked, then the track ended (unplugged headset, phone call, revoked)

export type MicKind = "permission" | "insecure" | "no_mic" | "mic_lost";

export class MicError extends Error {
  constructor(
    readonly kind: MicKind,
    message: string,
  ) {
    super(message);
    this.name = "MicError";
  }
}

const MESSAGES: Record<MicKind, string> = {
  permission: "Microphone permission was refused. Allow it in the browser and try again.",
  insecure: "This page is not secure, so the browser hides the microphone. Open the https address.",
  no_mic: "No working microphone was found, or another app is using it.",
  mic_lost: "The microphone stopped. Start again.",
};

export const micMessage = (kind: MicKind): string => MESSAGES[kind];

// Maps what getUserMedia throws (or a MicError) to a kind; null for anything else.
export function micKindOf(error: unknown): MicKind | null {
  if (error instanceof MicError) return error.kind;
  if (error instanceof DOMException || (error instanceof Error && "name" in error)) {
    switch (error.name) {
      case "NotAllowedError":
      case "SecurityError":
        return "permission";
      case "NotFoundError":
      case "NotReadableError":
      case "OverconstrainedError":
      case "AbortError":
        return "no_mic";
    }
  }
  return null;
}

export function micError(kind: MicKind): MicError {
  return new MicError(kind, micMessage(kind));
}
