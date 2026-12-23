import { router, type Href } from 'expo-router';

/** Where "Back" leads when a page was opened directly, and which pages are not at the top of a phone tab. */
const PARENT: Record<string, Href> = {
  '/profile': '/twin',
  '/openings': '/games',
  '/tree': '/games',
  '/prep': '/games',
  '/repertoire': '/study',
  '/drill': '/study',
  '/practice': '/study',
  '/endgames': '/study',
  '/predict': '/study',
  '/mistakes': '/study',
  '/game': '/games',
  '/replay': '/play',
  '/live': '/play',
  '/arena': '/play',
  '/debrief': '/games',
  '/opening': '/openings',
  '/folders': '/games',
  '/compare': '/twin',
  '/students': '/more',
  '/challenge': '/play',
  '/friends': '/play',
  '/guess': '/play',
  '/report': '/twin',
};

export function isNested(path: string): boolean {
  return path in PARENT;
}

/** The previous page, or the page's section if there is none (for example after a reload). */
export function goBack(path: string) {
  if (router.canGoBack()) router.back();
  else router.navigate(PARENT[path] ?? '/');
}
