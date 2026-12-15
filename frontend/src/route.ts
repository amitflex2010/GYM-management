/** The address of a screen. Account links use other paths, so the two never clash. */
export const href = (gymId: string, page: string, item?: string) =>
  `#/g/${gymId}/${page}${item ? `/${item}` : ""}`;
