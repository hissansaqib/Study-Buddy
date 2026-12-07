export function validateDisplayName(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return "Display name cannot be empty.";
  }
  if (trimmed.length > 120) {
    return "Display name must be 120 characters or fewer.";
  }
  return null;
}

export function validateSafeDirPreference(raw: string): string | null {
  if (!raw) return null;
  for (let i = 0; i < raw.length; i += 1) {
    const code = raw.charCodeAt(i);
    if (code < 32 || code === 127) {
      return "Directory path must not contain control characters.";
    }
  }
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.length > 512) {
    return "Directory path must be 512 characters or fewer.";
  }
  const parts = trimmed.replace(/\\/g, "/").split("/");
  if (parts.includes("..")) {
    return "Directory path must not contain '..' traversal segments.";
  }
  return null;
}

export function formatBackupSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  return `${(kb / 1024).toFixed(2)} MB`;
}
