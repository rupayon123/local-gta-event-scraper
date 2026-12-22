// Share the same choices across Explore and the calendar day view.
export const pageSizes = [6, 12, 18, 36, 72, 100, 150, 200];
export const defaultSize = 18;

export function readPaging(params) {
  const page = Number(params.get('page'));
  const size = Number(params.get('perPage'));
  return {
    page: Number.isSafeInteger(page) && page > 0 ? page : 1,
    size: pageSizes.includes(size) ? size : defaultSize,
  };
}

export function writePaging(params, page, size) {
  if (page > 1) params.set('page', page);
  else params.delete('page');
  if (size !== defaultSize) params.set('perPage', size);
  else params.delete('perPage');
}

export function pageBounds(count, requestedPage, size) {
  const pages = Math.max(1, Math.ceil(count / size));
  const page = Math.max(1, Math.min(requestedPage, pages));
  const start = (page - 1) * size;
  return {page, pages, start, end: Math.min(count, start + size)};
}

// Keep the current page in context, even at either end of a long result set.
export function pageLinks(page, pages, compact = false) {
  const width = Math.min(pages, compact ? 3 : 7);
  const first = Math.max(1, Math.min(page - Math.floor(width / 2), pages - width + 1));
  const links = Array.from({length: width}, (_, i) => first + i);
  if (!compact && first > 1) links.splice(0, 2, 1, null);
  if (!compact && first + width <= pages) links.splice(-2, 2, null, pages);
  return links;
}
