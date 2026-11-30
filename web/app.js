const $ = (id) => document.getElementById(id);
const status = (text) => { $("status").textContent = text; };
let config;
let chat;
let subject = "";
let revision;
let opening = "";
let awaitingClarification = false;
let busy = false;
let generation = 0;
let controller;
let capture;

function node(tag, text, className) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function renderReply(card, { text, annotations = [] }) {
  // Citation offsets refer to the original Unicode text, including Markdown markers.
  const offsets = [0];
  for (const char of text) offsets.push(offsets.at(-1) + char.length);
  const sources = annotations
    .filter(({ end_index, url }) => Number.isInteger(end_index) && offsets[end_index] !== undefined
      && typeof url === "string" && /^https?:\/\//i.test(url))
    .sort((a, b) => a.end_index - b.end_index);
  let nextSource = 0;

  function appendText(target, start, end) {
    while (nextSource < sources.length && offsets[sources[nextSource].end_index] <= end) {
      const source = sources[nextSource++];
      const position = Math.max(start, offsets[source.end_index]);
      target.append(text.slice(start, position));
      const link = node("a", " [" + (source.title || "Source") + "]");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      target.append(link);
      start = position;
    }
    target.append(text.slice(start, end));
  }

  function inline(target, start, end) {
    const segmentStart = start;
    const emphasis = /\*\*([^*]+)\*\*|__([^_]+)__|\*([^*\n]+)\*/g;
    for (const match of text.slice(start, end).matchAll(emphasis)) {
      const position = segmentStart + match.index;
      appendText(target, start, position);
      const bold = match[1] !== undefined || match[2] !== undefined;
      const width = bold ? 2 : 1;
      const element = node(bold ? "strong" : "em");
      appendText(element, position + width, position + match[0].length - width);
      target.append(element);
      start = position + match[0].length;
    }
    appendText(target, start, end);
  }

  let list;
  let paragraph;
  let start = 0;
  for (const line of text.split("\n")) {
    const end = start + line.length;
    const heading = /^(#{1,6})[ \t]+/.exec(line);
    const bullet = /^ {0,3}([-+*]|\d+[.)])[ \t]+/.exec(line);
    if (heading) {
      const title = node("h" + Math.min(6, heading[1].length + 2));
      inline(title, start + heading[0].length, end);
      card.append(title);
    } else if (bullet) {
      const tag = /^\d/.test(bullet[1]) ? "ol" : "ul";
      if (list?.localName !== tag) {
        list = node(tag);
        card.append(list);
      }
      const item = node("li");
      if (tag === "ol") item.value = Number.parseInt(bullet[1], 10);
      inline(item, start + bullet[0].length, end);
      list.append(item);
    } else if (line.trim()) {
      if (!paragraph) {
        paragraph = node("p");
        card.append(paragraph);
      } else {
        paragraph.append("\n");
      }
      inline(paragraph, start, end);
    }
    if (!bullet) list = undefined;
    if (heading || bullet || !line.trim()) paragraph = undefined;
    start = end + 1;
  }
  if (nextSource < sources.length) appendText(card, text.length, text.length);
}

function appendMessage(role, result) {
  const card = node("article", "", role);
  card.append(node("strong", role === "user" ? "You" : "Honest Lens"));
  if (typeof result === "string") {
    if (role === "user") card.append(node("p", result));
    else renderReply(card, { text: result });
  }
  for (const part of result.live || []) renderReply(card, part);
  $("messages").append(card);
  $("messages").scrollTop = $("messages").scrollHeight;
}

function appendReply(result) {
  if (result.subject_display) $("subject").textContent = result.subject_display + " · Locked";
  appendMessage("assistant", result.reply || result);
}

async function api(action, data = {}) {
  return call("/api/chat", JSON.stringify({ chat, action, ...data }), { "Content-Type": "application/json" });
}

async function call(path, body, headers) {
  const response = await fetch(path, { method: "POST", body, headers, signal: controller.signal });
  const result = await response.json();
  if (!response.ok) {
    if (result.live_unavailable) {
      showMode({ ...config, live: false, key_rejected: result.key_rejected });
    }
    throw new Error(result.error);
  }
  return result;
}

function showMode(state) {
  config = state;
  $("mode").textContent = state.live ? "Live research" : "Sample mode";
  $("sample").hidden = state.live || !state.sample;
  $("voice-notice").hidden = state.live;
  $("voice-notice-detail").textContent = state.key_rejected
    ? "OpenAI rejected the site's key. The site owner can replace it in Render."
    : "The site owner can configure a key in Render.";
  if (!state.live) $("voice-consent").hidden = true;
}

function syncControls() {
  $("send").disabled = busy || !!capture;
  $("record").disabled = busy;
  $("sample").disabled = busy || !!capture;
  $("retry").disabled = busy;
  for (const control of $("confirmation").querySelectorAll("button")) control.disabled = busy || !!capture;
}

async function run(task, message, after) {
  if (busy) return;
  const current = generation;
  busy = true;
  controller = new AbortController();
  syncControls();
  status(message);
  try {
    const apply = await task();
    if (current === generation) {
      apply?.();
      if (!after) status("");
    }
  } catch (error) {
    if (current === generation) status(error.message);
    return;
  } finally {
    if (current === generation) {
      busy = false;
      syncControls();
    }
  }
  if (current === generation) after?.();
}

function showProposal(result) {
  revision = result.revision;
  awaitingClarification = !result.choices.length && config?.live;
  $("confirmation").hidden = false;
  $("composer").hidden = !!result.choices.length;
  const options = $("choices");
  options.replaceChildren();
  $("question").textContent = result.choices.length
    ? "What do you want to check?"
    : config?.live
      ? "Which product, food, or other subject did that claim refer to?"
      : "Try the sample message or enable live research to suggest subjects from your own message.";
  for (const choice of result.choices) {
    const button = node("button", choice, "primary");
    button.type = "button";
    button.addEventListener("click", () => confirmSubject(choice));
    options.append(button);
  }
  (options.firstElementChild || $("message")).focus();
}

function researchOpening() {
  run(async () => {
    const result = await api("research_opening");
    return () => {
      $("retry").hidden = true;
      appendReply(result);
    };
  }, "Checking your original message…");
}

function confirmSubject(choice) {
  run(async () => {
    const result = await api("confirm", { revision, subject: choice });
    if (!result.subject) throw new Error("The subject could not be locked.");
    return () => {
      subject = result.subject;
      $("subject").textContent = subject + " · Locked";
      $("confirmation").hidden = true;
      $("composer").hidden = false;
      $("retry").hidden = false;
    };
  }, "Locking subject…", researchOpening);
}

async function processMessage(text) {
  const selected = subject;
  const clarification = !selected && awaitingClarification;
  const activeChat = chat;
  const activeGeneration = generation;
  const currentChat = activeChat || (await api("open")).chat;
  if (activeGeneration !== generation) return;
  chat = currentChat;
  const result = await api(selected ? "message" : clarification ? "clarify" : "begin", {
    message: text, revision,
  });
  return () => {
    $("message").value = "";
    appendMessage("user", text);
    if (selected) appendReply(result);
    else {
      opening = clarification ? opening + "\n\nClarification: " + text : text;
      showProposal(result);
    }
  };
}

$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("message").value.trim();
  if (!text || capture) return;
  run(() => processMessage(text), subject ? "Checking your message…" : "Identifying the subject…");
});
$("rephrase").addEventListener("click", () => {
  awaitingClarification = false;
  $("confirmation").hidden = true;
  $("composer").hidden = false;
  $("messages").replaceChildren();
  $("message").value = opening;
  $("message").focus();
});
$("retry").addEventListener("click", researchOpening);

function monitorMic(stream) {
  const meter = $("mic-level");
  const display = $("mic-monitor");
  let audio;
  let frame;
  let stopped = false;
  const cleanup = () => {
    stopped = true;
    cancelAnimationFrame(frame);
    if (audio && audio.state !== "closed") audio.close().catch(() => {});
    meter.value = 0;
    display.hidden = true;
  };
  try {
    const AudioEngine = window.AudioContext || window.webkitAudioContext;
    if (!AudioEngine) return cleanup;
    audio = new AudioEngine();
    const analyser = audio.createAnalyser();
    analyser.fftSize = 1024;
    const source = audio.createMediaStreamSource(stream);
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let level = 0;
    function update() {
      analyser.getFloatTimeDomainData(samples);
      let energy = 0;
      for (const sample of samples) energy += sample * sample;
      const rms = Math.sqrt(energy / samples.length);
      const target = Math.min(1, Math.max(0, (rms - 0.012) * 10));
      level += (target - level) * (target > level ? 0.5 : 0.24);
      if (level < 0.01) level = 0;
      meter.value = level;
      frame = requestAnimationFrame(update);
    }
    audio.resume().then(() => {
      if (stopped) return;
      display.hidden = false;
      update();
    }).catch(cleanup);
  } catch {
    cleanup();
  }
  return cleanup;
}

function stopRecording(discard) {
  if (!capture) return;
  const item = capture;
  capture = undefined;
  item.discard = discard;
  clearTimeout(item.timer);
  item.stopMonitor?.();
  if (item.recorder.state !== "inactive") item.recorder.stop();
  item.stream.getTracks().forEach((track) => track.stop());
  $("record").textContent = "🎙 Record";
  $("record").setAttribute("aria-label", "Record with microphone");
  $("discard").hidden = true;
  syncControls();
}

$("record").addEventListener("click", () => {
  if (capture) {
    stopRecording(false);
    return;
  }
  if (!config?.live) {
    status(config ? "Voice transcription is unavailable in Sample mode." : "The app is still connecting. Try again shortly.");
    return;
  }
  $("voice-consent").hidden = false;
  if (!$("consent").checked) {
    status("Confirm audio processing consent, then click Record.");
    $("consent").focus();
    return;
  }
  run(async () => {
    const activeGeneration = generation;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (activeGeneration !== generation) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    try {
      const mimeType = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"]
        .find((type) => MediaRecorder.isTypeSupported(type));
      if (!mimeType) throw new Error("This browser has no supported recording format. You can type your message.");
      const recorder = new MediaRecorder(stream, { mimeType });
      const chunks = [];
      const item = { recorder, stream };
      recorder.addEventListener("dataavailable", (event) => chunks.push(event.data));
      recorder.addEventListener("stop", () => {
        if (capture === item) stopRecording(false);
        if (item.discard || activeGeneration !== generation || !$("consent").checked) return;
        run(async () => {
          const audio = new Blob(chunks, { type: recorder.mimeType });
          if (!audio.size) throw new Error("The recording was empty. Try speaking for a few seconds before sending.");
          const { text } = await call("/api/transcribe", audio, {
            "Content-Type": audio.type, "X-Audio-Consent": "yes",
          });
          if (activeGeneration !== generation) return;
          if (!text.trim()) throw new Error("No speech was detected. Try recording again or type your message.");
          $("message").value = text;
          status(subject ? "Checking your message…" : "Identifying the subject…");
          try {
            return await processMessage(text.trim());
          } catch (error) {
            const next = config?.live ? "Select Send to retry." : "You can retry when live access is restored.";
            throw new Error(error.message + " Your transcript is in the message box. " + next);
          }
        }, "Transcribing…");
      });
      recorder.start();
      return () => {
        capture = item;
        item.stopMonitor = monitorMic(stream);
        item.timer = setTimeout(() => stopRecording(false), 60000);
        $("record").textContent = "Stop and send";
        $("record").setAttribute("aria-label", "Stop and send");
        $("discard").hidden = false;
        status("Recording…");
      };
    } catch (error) {
      stream.getTracks().forEach((track) => track.stop());
      throw error;
    }
  }, "Opening the microphone…", () => {});
});

$("discard").addEventListener("click", () => {
  stopRecording(true);
  status("Recording discarded.");
});
$("consent").addEventListener("change", () => {
  if (!$("consent").checked && capture) {
    stopRecording(true);
    status("Recording discarded.");
  }
});
$("new-chat").addEventListener("click", () => {
  generation += 1;
  controller?.abort();
  stopRecording(true);
  chat = undefined;
  subject = "";
  revision = undefined;
  opening = "";
  awaitingClarification = false;
  busy = false;
  $("subject").textContent = "New conversation";
  $("messages").replaceChildren();
  $("composer").reset();
  $("composer").hidden = false;
  $("voice-consent").hidden = true;
  $("confirmation").hidden = true;
  $("retry").hidden = true;
  status("");
  syncControls();
  $("message").focus();
});
$("sample").addEventListener("click", () => {
  if (subject || awaitingClarification) $("new-chat").click();
  $("message").value = config.sample;
  $("message").focus();
});

fetch("/api/config").then((response) => {
  if (!response.ok) throw new Error();
  return response.json();
}).then(showMode).catch(() => {
  $("mode").textContent = "Connection unavailable";
  status("Could not connect. Reload the page to try again.");
});
