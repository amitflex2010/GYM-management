import * as SecureStore from "expo-secure-store";

const TOKEN = "gymflow.phone.token";
const NAME = "gymflow.phone.name";

/** The sign-in lives in the phone's secure storage (Keychain / Keystore), not in plain files. */
export async function loadSession(): Promise<{ token: string; name: string } | null> {
  const token = await SecureStore.getItemAsync(TOKEN);
  if (!token) return null;
  return { token, name: (await SecureStore.getItemAsync(NAME)) ?? "" };
}

export async function saveSession(token: string, name: string): Promise<void> {
  await SecureStore.setItemAsync(TOKEN, token);
  await SecureStore.setItemAsync(NAME, name);
}

export async function clearSession(): Promise<void> {
  await SecureStore.deleteItemAsync(TOKEN);
  await SecureStore.deleteItemAsync(NAME);
}
