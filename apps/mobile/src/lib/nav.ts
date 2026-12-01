import { router, type Href } from 'expo-router';

/** Where "Back" leads when a page was opened directly, and which pages are not at the top of a phone tab. */
const PARENT: Record<string, Href> = {
  '/profile': '/more',
  '/openings': '/more',
  '/tree': '/more',
  '/prep': '/more',
  '/twin': '/more',
  '/coach': '/more',
  '/repertoire': '/study',
  '/drill': '/study',
  '/game': '/games',
  '/replay': '/play',
  '/live': '/play',
};

export function isNested(path: string): boolean {
  return path in PARENT;
}

/** The previous page, or the page's section if there is none (for example after a reload). */
export function goBack(path: string) {
  if (router.canGoBack()) router.back();
  else router.navigate(PARENT[path] ?? '/');
}
