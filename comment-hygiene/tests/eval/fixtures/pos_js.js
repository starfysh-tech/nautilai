// Synthetic fixture for the comment-hygiene eval. Planted problems on purpose.
let count = 0;
count = count + 1; // add one to count
function check(items) {
  for (const item of items) {
    if (!item) {
      return false;
    } // if
  } // for
  return true;
}
// TODO make this faster
// copied from stackoverflow
function slow() {}
// docs at http://legacy.example.net/api
// const legacy = loadLegacy();
// legacy.start();
