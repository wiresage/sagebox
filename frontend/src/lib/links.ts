/** How a link to another site opens: in a new tab, so SageBox stays where it is. */
export function externalLink(): { target: '_blank'; rel: string } {
  return { target: '_blank', rel: 'noopener noreferrer' }
}
