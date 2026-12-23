// Starts the film from the large button on the home and Film pages.
const cover = document.querySelector("#film-start");
const video = document.querySelector("#flagship");
const caption = document.querySelector("#film-start-label");
const status = document.querySelector("#film-status");
const source = video.querySelector("source");
let failed = false;

function filmFailed() {
  failed = true;
  cover.hidden = false;
  cover.disabled = false;
  video.controls = false;
  caption.textContent = "Try the film again";
  status.textContent = "The local film could not be played. The transcript is still available.";
}
function filmReady() {
  if (!failed) return;
  failed = false;
  status.textContent = "";
  caption.textContent = "Play the recovery film";
}
// A missing file is reported on the <source> element, a damaged one on the video.
for (const media of [video, source]) media.addEventListener("error", filmFailed);
video.addEventListener("loadedmetadata", filmReady);
video.addEventListener("playing", () => { cover.hidden = true; video.controls = true; });

cover.hidden = false;
video.controls = false; // The large button stands in for the player controls until the film starts.
cover.addEventListener("click", async () => {
  cover.disabled = true;
  caption.textContent = "Loading the film…";
  if (failed) {
    status.textContent = "";
    video.load();
  }
  try {
    await video.play();
    video.focus({preventScroll:true});
  } catch (error) {
    if (failed || video.error || error.name === "NotSupportedError") filmFailed();
    else { // The browser refused to start it. The film itself is fine.
      cover.hidden = true;
      video.controls = true;
      video.focus({preventScroll:true});
      status.textContent = "Use the player controls or open the video file.";
    }
  }
  cover.disabled = false;
});
// "No source" is also the normal state just before loading starts, so it proves nothing by itself.
// Loading again makes a file that is really missing report its error to the listeners above.
if (video.error || video.networkState === HTMLMediaElement.NETWORK_NO_SOURCE) video.load();
