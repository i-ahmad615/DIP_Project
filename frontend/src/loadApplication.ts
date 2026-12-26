import daylight from './assets/cover/daylight.webp';
import frosted from './assets/cover/frosted.webp';

/**
 * Everything after the login page, with the library for charts and the background. Loaded
 * separately, so that the login page opens sooner.
 */
export function loadApplication() {
  for (const image of [daylight, frosted]) new Image().src = image;
  return import('./components/Application');
}
