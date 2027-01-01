/** Works over plain HTTP from another device, where browsers hide crypto.randomUUID. */
export const newId = (): string => Array.from(
  crypto.getRandomValues(new Uint8Array(16)),
  byte => byte.toString(16).padStart(2, '0'),
).join('');
