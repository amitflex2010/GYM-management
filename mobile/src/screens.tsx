import { useState } from "react";
import { ActivityIndicator, Pressable, Text, TextInput, View } from "react-native";
import type { Outcome } from "./flow";
import { colors, styles } from "./theme";

function Button(props: { label: string; onPress: () => void; busy?: boolean; big?: boolean; quiet?: boolean }) {
  const { label, onPress, busy, big, quiet } = props;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={busy}
      onPress={onPress}
      style={[quiet ? styles.quiet : styles.button, big && styles.big, busy && { opacity: 0.6 }]}
    >
      {busy ? (
        <ActivityIndicator color={quiet ? colors.muted : colors.onAccent} />
      ) : (
        <Text style={quiet ? styles.quietText : [styles.buttonText, big && styles.bigText]}>{label}</Text>
      )}
    </Pressable>
  );
}

/** The first time only: the member signs in with the email and password they use for the gym. */
export function SignInScreen(props: {
  waitingForTag: boolean;
  onSignIn: (email: string, password: string) => Promise<string | null>;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit() {
    setBusy(true);
    setError("");
    const problem = await props.onSignIn(email.trim(), password);
    setBusy(false);
    if (problem) setError(problem);
  }

  return (
    <View style={styles.screen}>
      <Text style={styles.title}>Sign in to check in</Text>
      <Text style={styles.body}>
        Use the email and password you use for your gym. You only do this once on this phone
        {props.waitingForTag ? "; then you can check in right away." : "."}
      </Text>
      <Text style={styles.label}>Email</Text>
      <TextInput
        style={styles.input}
        value={email}
        onChangeText={setEmail}
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        textContentType="username"
        accessibilityLabel="Email"
      />
      <Text style={styles.label}>Password</Text>
      <TextInput
        style={styles.input}
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        autoComplete="current-password"
        textContentType="password"
        accessibilityLabel="Password"
        onSubmitEditing={submit}
      />
      {error ? <Text style={styles.error}>{error}</Text> : null}
      <Button label="Sign in" onPress={submit} busy={busy} />
    </View>
  );
}

/** A tag was tapped. One big button, and the answer. */
export function CheckInScreen(props: {
  name: string;
  outcome: Outcome | null;
  busy: boolean;
  onCheckIn: () => void;
  onDone: () => void;
  onSignInAgain: () => void;
}) {
  const { outcome } = props;
  if (outcome?.kind === "done") {
    const { tap } = outcome;
    return (
      <View style={styles.screen}>
        <View style={styles.card}>
          <Text style={[styles.result, { color: colors.good }]}>
            {tap.result === "already_checked_in" ? "Already checked in" : "You're checked in"}
          </Text>
          <Text style={styles.body}>
            {tap.first_name}, welcome to {tap.gym}
            {tap.branch !== tap.gym ? `, ${tap.branch}` : ""}.
            {tap.time ? ` ${tap.result === "already_checked_in" ? "Checked in at" : "Time:"} ${tap.time}.` : ""}
          </Text>
        </View>
        <Button label="Done" onPress={props.onDone} />
      </View>
    );
  }
  if (outcome?.kind === "refused") {
    return (
      <View style={styles.screen}>
        <View style={styles.card}>
          <Text style={[styles.result, { color: colors.bad }]}>Not checked in</Text>
          <Text style={styles.body}>{outcome.tap.reason ?? "Please ask the front desk."}</Text>
        </View>
        <Button label="Done" onPress={props.onDone} />
      </View>
    );
  }
  if (outcome?.kind === "sign_in_again") {
    return (
      <View style={styles.screen}>
        <Text style={styles.title}>Please sign in again</Text>
        <Text style={styles.body}>This phone was signed out, for example after a password change.</Text>
        <Button label="Sign in" onPress={props.onSignInAgain} />
      </View>
    );
  }
  return (
    <View style={styles.screen}>
      <Text style={styles.title}>{props.name ? `Hi ${props.name.split(" ")[0]}` : "Check in"}</Text>
      <Text style={styles.body}>You are at the gym entrance. Tap to check in.</Text>
      {outcome ? <Text style={styles.error}>{outcome.message}</Text> : null}
      <Button label="Check in" onPress={props.onCheckIn} busy={props.busy} big />
      <Button label="Cancel" onPress={props.onDone} quiet />
    </View>
  );
}

/** Signed in, no tag yet: wait for a tap, or scan one. */
export function HomeScreen(props: {
  name: string;
  canScan: boolean;
  notice: string;
  onScan: () => void;
  onScanQr: () => void;
  onSignOut: () => void;
}) {
  return (
    <View style={styles.screen}>
      <Text style={styles.title}>{props.name ? `Hi ${props.name.split(" ")[0]}` : "GymFlow"}</Text>
      <Text style={styles.body}>
        Hold your phone to the tag at the gym entrance and this app will open ready to check you in. You can also scan the QR code there.
      </Text>
      {props.notice ? <Text style={styles.error}>{props.notice}</Text> : null}
      <Button label="Scan QR code" onPress={props.onScanQr} />
      {props.canScan && <Button label="Scan the tag" onPress={props.onScan} quiet />}
      <Button label="Sign out of this phone" onPress={props.onSignOut} quiet />
    </View>
  );
}

export function Starting() {
  return (
    <View style={styles.screen}>
      <ActivityIndicator color={colors.accent} size="large" />
    </View>
  );
}
