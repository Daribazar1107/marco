// Why the microphone did not open, in Mongolian. getUserMedia gives the reason in error.name.
export function micError(error: unknown): string {
  const name = (error as Error)?.name || "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return (
      "Микрофоны зөвшөөрөл хаалттай байна. Safari: Settings → Websites → Microphone → localhost → Allow. " +
      "Chrome: хаягийн мөрний зүүн талын тэмдэг → Microphone → Allow. " +
      "Дараа нь хуудсаа дахин ачаална уу."
    );
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") return "Микрофон олдсонгүй. Микрофон залгагдсан эсэхийг шалгана уу.";
  if (name === "NotReadableError" || name === "AbortError") {
    return "Микрофоныг өөр програм ашиглаж байна (Zoom, FaceTime гэх мэт). Түүнийг хаагаад дахин оролдоно уу.";
  }
  return "Микрофон нээгдсэнгүй (" + (name || (error as Error)?.message || "алдаа") + ").";
}
