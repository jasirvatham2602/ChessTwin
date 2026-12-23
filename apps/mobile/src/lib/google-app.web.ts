// In the browser Google sign-in is an ordinary page visit (see SignIn.tsx).
export const GOOGLE_IN_APP = false;
export const NEEDS_BUILD = false;
export async function googleInApp(): Promise<'done' | 'cancelled'> {
  return 'cancelled';
}
