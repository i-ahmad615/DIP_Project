/**
 * Everything after the login page, with the library for charts. Loaded separately, so that
 * the login page opens sooner.
 */
export const loadApplication = () => import('./components/Application');
