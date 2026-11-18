if (location.hash.startsWith('#record='))
  history.replaceState(
    null,
    '',
    location.pathname +
      location.search +
      '#/records/' +
      encodeURIComponent(decodeURIComponent(location.hash.slice(8)))
  );
if (location.hash === '#register')
  history.replaceState(null, '', location.pathname + location.search + '#/register');
