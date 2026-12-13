// account-email-confirmed.html: where the link in older sign-up code emails lands
// (TabSentry#171, #192, #579). Sign-up emails carry a code only since #591, and this
// page takes no session from its address: a link carrying one could be someone else's
// (login CSRF). Whatever the address holds, the page shows the same words, which say
// to enter the code, and sends nothing. Loaded as a file, not inline, so the page's CSP
// can allow only the site's own scripts.
document.addEventListener('DOMContentLoaded', () => {
  AccountPage.renderIcons();  // on tabsidecar.com mock.js has drawn them already
  // No link type is accepted, so this never returns a token. It still says whether the
  // address holds link parameters (a session or an error), which leave the address bar.
  const link = AccountPage.readThisLink([]);
  if (link.clearAddress) history.replaceState(null, document.title, location.pathname);
});
