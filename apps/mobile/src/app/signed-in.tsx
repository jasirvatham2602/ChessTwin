import { Redirect } from 'expo-router';

/** Android also opens the address that Google sign-in comes back to (lib/google-app.ts); the app is already signing in. */
export default function SignedIn() {
  return <Redirect href="/" />;
}
