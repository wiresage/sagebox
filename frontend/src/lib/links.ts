/**
 * How a link to another site opens. In a browser it gets a new tab, so SageBox stays where it is. The desktop window refuses new
 * windows and hands an ordinary link to the system browser, so there it must stay an ordinary link.
 */
export function externalLink(): { target?: '_blank'; rel: string } {
  return navigator.userAgent.includes('QtWebEngine') ? { rel: 'noopener noreferrer' } : { target: '_blank', rel: 'noopener noreferrer' }
}
