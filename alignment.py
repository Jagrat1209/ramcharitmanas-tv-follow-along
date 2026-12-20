"""Local Hindi CTC acoustic scoring against the current book neighbourhood."""

import json
import os
from functools import lru_cache
from pathlib import Path
from statistics import median

from audio_input import AudioError, QUIET_RMS
from tune import TuneTracker, pitch_frames, voiced
from audio_sync import DOHA_REFRAIN, PRINTED_PREFIX, Match


MODEL_DIR = Path(__file__).resolve().parent / "audio-tools" / "indic-hi"
RATE = 16000
CONSONANTS = (
    "कख", "गघ", "चछ", "जझ", "टठतथ", "डढदध", "णन", "पफ", "बभव", "म",
    "य", "रऋृ", "ल", "शषस", "ह",
)
GROUP = {letter: i for i, letters in enumerate(CONSONANTS) for letter in letters}
SOUNDS = {letter: chr(65 + i) for i, letters in enumerate(
    CONSONANTS + ("आा", "इईिी", "उऊुू", "एऐेै", "ओऔोौ")
) for letter in letters}
CHANTS = ("सियावर रामचंद्र की जय", "शंकर", "जय जय सियाराम जय जय हनुमान",
          "बोलो सियापति रामचंद्र की जय", "हर हर महादेव", "राम राम राम राम")
HOLDS = tuple("".join(line) for line in DOHA_REFRAIN) + CHANTS
SUNG_HOLDS = HOLDS + ("हनुमत डटे रहो आसन पर जब तक कथा राम की हो",)
FAST_MODES = ("aggressive", "very_aggressive")
EVENT_MODES = ("safe", "balanced", *FAST_MODES)
ESTIMATE_GRACE = 1.2


def reduce_backing(np, samples):
    """Estimate persistent accompaniment from the past window only.

    Keep a gain floor to preserve sustained notes. Bypass clean, dynamic
    speech and use overlap-add to avoid chopping the reader at frame edges.
    """
    if len(samples) < 12000:
        return samples
    size, hop = 512, 256
    pad = np.pad(samples, (hop, size))
    frames = np.lib.stride_tricks.sliding_window_view(pad, size)[::hop]
    win = np.sqrt(np.hanning(size)).astype("float32")
    spec = np.fft.rfft(frames * win)
    power = np.abs(spec)**2
    floor = np.percentile(power, 25, axis=0)
    if floor.sum() < .018 * power.mean(axis=0).sum():
        return samples
    # Reduce steady tones and bass from drum / distant speaker pickup.
    gain = np.sqrt(np.maximum(.12, 1 - 2.0 * floor / (power + 1e-8)))
    gain[:, :5] *= .35
    restored = np.fft.irfft(spec * gain, n=size) * win
    result = np.zeros_like(pad)
    for i, frame in enumerate(restored):
        result[i*hop:i*hop+size] += frame
    return result[hop:hop+len(samples)]


def mono_samples(np, window):
    samples = np.frombuffer(window.pcm, dtype="<i2").astype("float32") / 32768
    if window.channels > 1:
        samples = samples.reshape(-1, window.channels).mean(axis=1)
    if window.rate != RATE:
        ratio = window.rate / RATE
        width = round(ratio)
        if width > 1:
            samples = np.convolve(samples, np.full(width, 1 / width, dtype="float32"), mode="same")
        positions = np.arange(int(len(samples) / ratio)) * ratio
        samples = np.interp(positions, np.arange(len(samples)), samples).astype("float32")
    return samples


@lru_cache(maxsize=512)
def consonants(text):
    return tuple(GROUP[ch] for ch in text if ch in GROUP)


@lru_cache(maxsize=256)
def sounds(text):
    return "".join(SOUNDS[ch] for ch in text if ch in SOUNDS)


class TurnTiming:
    """Estimate the end of two sung lines from distinct positions in either line.

    A short history of accepted blocks can stabilize the local estimate.
    A forecast alone can offer the next block only with timed fallback enabled.
    """
    def __init__(self):
        self.points = []
        self.due = self.period = None
        self.recent = ()
        self.repeated = False
        self.quiet_since = self.last_quiet = None
        self.first_voice = self.last_voice = None
        self.handover = None
        self.paused = False

    def voice(self, end):
        if self.first_voice is None:
            self.first_voice = end
        if self.last_quiet is not None and (self.last_voice is None or self.last_quiet>self.last_voice):
            gap = self.last_quiet-self.quiet_since
            # A mid-line pause followed by a restart is distinct from an
            # entire missing response. Require actual words after a pause.
            if self.last_voice is not None and 1.8<=gap<.30*(self.period or 16):
                self.paused = True
        self.last_voice = end

    def quiet(self, end):
        if self.last_quiet is None or end-self.last_quiet > .85:
            self.quiet_since = end
            self.handover = None
            if self.recent and self.last_voice and end-self.last_voice<1.5:
                period = median(self.recent)
                # The previous return was identified. Check the length of the
                # newly audible stretch before timing an inaudible response.
                if .22*period <= end-self.first_voice <= .60*period:
                    self.handover = end-.28+period/2
        self.last_quiet = end
        if end-self.quiet_since > min(15,.72*(self.period or 21)):
            self.points.clear()
            self.recent = ()
            self.handover = None
            self.due = self.period = None
            return
        if (self.due is None and end-self.quiet_since >= 3 and len(self.points)>=2
                and .28 <= self.points[-1][1] <= .47
                and self.points[-1][1]-self.points[0][1] >= .035):
            # If only two locations survived, a sustained drop can supply a
            # provisional half-way anchor. The 280 ms level meter trails it.
            half = self.quiet_since-.28
            periods = [(half-t)/(.5-p) for t,p in self.points if .1 <= p <= .43]
            if len(periods)>=2 and min(periods)>=9 and max(periods)<=24 and max(periods)-min(periods)<3:
                self.period = median(periods)
                self.due = half+self.period/2

    def returning(self, now):
        return (self.last_quiet is not None and self.period is not None
                and max(3, .33*self.period) <= self.last_quiet-self.quiet_since <= .65*self.period
                and 0 < now-self.last_quiet <= 2 and self.due is not None
                and -.12*self.period <= now-self.due <= 3.5 and self.points
                and .28 <= self.points[-1][1] <= .55)

    def add(self, now, position):
        if self.points:
            t, p = self.points[-1]
            if position < p - .08 or now-t > 11:
                self.points.clear()
                self.due = None
                self.recent = ()
                self.repeated = True
            elif position <= p:
                return
        self.points.append((now,position))
        points = self.points
        if self.recent and len(points) >= 2 and position-points[0][1] >= .035:
            self.period = median(self.recent)
            self.due = median(t+(1-p)*self.period for t,p in points[-4:])
        if len(points) < 3 or position - points[0][1] < .09:
            return
        # Short consonant runs are uneven. Use slopes over separated anchors,
        # then fit the intercept to the most recent sung phrase.
        periods = [(t-a)/(p-b) for t,p in points for a,b in points
                   if p-b >= .08 and t-a >= .85]
        if not periods:
            return
        period = median(periods)
        if not 9 <= period <= 24:
            self.due = None
            return
        estimates = [t+(1-p)*period for t,p in points[-6:]]
        if self.recent and abs(median(self.recent)-period) < 3:
            period = (period*2+median(self.recent))/3
            estimates = [t+(1-p)*period for t,p in points[-6:]]
        self.period = period
        self.due = median(estimates) if max(estimates)-min(estimates) <= 1.65 else None

    def near(self, now):
        return self.due is not None and -.45 <= now-self.due <= 2.1

    def forecast(self, now):
        """Estimate one return from the current block. Never free-run from history."""
        if self.repeated or self.paused:
            return None
        if not self.points:
            if (self.handover and self.last_quiet-self.quiet_since>=3
                    and now<=self.handover+ESTIMATE_GRACE+1.5):
                return self.handover+ESTIMATE_GRACE
            return None
        last, pos = self.points[-1]
        span = pos-self.points[0][1]
        due, period = self.due, self.period
        # A late second line can be the only audible part of a block.
        if due is None and pos >= .9 and span >= .1:
            period = (last-self.points[0][0])/span
            if 9 <= period <= 24:
                due = last+(1-pos)*period
        # A silent second line provides a half-way landmark. One clear
        # location plus an already learned cadence can confirm the handover.
        if .29 <= pos <= .55:
            gap = self.quiet_since
            if gap is not None and gap>last and self.last_quiet-gap>=3:
                half = gap-.28
                if self.recent and abs(half-last-(.5-pos)*median(self.recent))<=1.7:
                    period = median(self.recent)
                    due = half+period/2
                elif due and period and span>=.035 and abs(half-(due-period/2))<=2:
                    due = max(due,half+period/2)
                else:
                    return None
            elif span<.12 or len(self.points)<3:
                return None
        elif pos<.82 or span<.09 or len(self.points)<2:
            return None
        if not due or not period or not 9<=period<=24:
            return None
        deadline = due + ESTIMATE_GRACE
        # Do not publish a stale forecast after a stalled decoder or device.
        if now>deadline+1.5 or deadline-last>period*.79+ESTIMATE_GRACE:
            return None
        return deadline

    def learned(self):
        """Only carry well-supported two-line periods past an accepted move."""
        if self.repeated:
            return ()
        if (self.due is not None and len(self.points)>=3 and self.period
                and self.points[-1][1]-self.points[0][1] >= .15):
            return (*self.recent,self.period)[-4:]
        return self.recent


@lru_cache(maxsize=512)
def tagged_phones(text):
    """Consonant groups paired with their first explicit vowel, if present."""
    result = []
    for ch in text:
        if ch in GROUP:
            result.append((GROUP[ch],""))
        elif result and ch in SOUNDS and not result[-1][1]:
            result[-1] = (result[-1][0], SOUNDS[ch])
    return tuple(result)


def after_missing_line(matcher,index,heard):
    """An isolated voice after a long gap needs a distinctive vowel as well."""
    expected = tagged_phones("".join(matcher.verses[index+1]))[:3]
    observed = tagged_phones(heard)
    if len(expected)!=3 or len(observed) not in (3,4) or not expected[-1][1]:
        return None
    # An aspirated attack may be rendered as an extra ह.
    if len(observed)==4 and observed[1][0]==GROUP["ह"]:
        observed = observed[:1]+observed[2:]
    key = tuple(p for p,_ in expected)
    if (len(set(key))<3 or observed[-1]!=expected[-1]
            or tuple(p for p,_ in observed)!=key):
        return None
    rivals = ["".join(matcher.verses[j]) for j in matcher.nearby(index) if j != index+1]
    for line in (*rivals,*SUNG_HOLDS):
        tags = tagged_phones(line)
        if any(tags[j+2]==expected[-1] and tags[j][0]==key[0] and tags[j+1][0]==key[1]
               for j in range(len(tags)-2)):
            return None
    return Match(matcher.ids[index],matcher.ids[index+1],3,0,None,"return_after_gap")


def sung_opening(matcher, index, heard, near):
    """Score a returning singer against adjacent lyrics, repeats and common chants."""
    phones = consonants(heard)[-10:]
    if len(phones) < 3:
        return None
    next_text = "".join(matcher.verses[index+1])
    rivals = [consonants("".join(matcher.verses[j])) for j in matcher.nearby(index) if j != index+1]
    rivals.extend(consonants(text) for text in SUNG_HOLDS)
    result = prefix_match(phones, consonants(next_text), rivals, 3 if near else 4)
    # A conjunct ह can disappear in singing (e.g. तुम्हार). Require a longer
    # distinctive prefix, and project the same variant onto competing lines.
    if not result and "्ह" in next_text[:18]:
        rivals.extend(consonants("".join(matcher.verses[j]).replace("्ह",""))
                      for j in matcher.nearby(index) if j != index+1)
        result = prefix_match(phones, consonants(next_text.replace("्ह","")), rivals, 5)
    if result:
        timed = result < 4 or (result == 4 and len(set(consonants(next_text)[:4])) < 4)
        cue = "timed_return" if timed else "sung_opening"
        return Match(matcher.ids[index],matcher.ids[index+1],result,0,None,cue)
    return None


def prefix_match(phones, prefix, rivals, minimum):
    for n in range(min(len(prefix),len(phones),7), minimum-1, -1):
        key = prefix[:n]
        if len(set(key)) < (4 if n==4 and minimum>=4 else 3):
            continue
        # A sung grace note or breath sometimes introduces a spurious consonant.
        # Require five true sounds and both ends before permitting one insertion.
        for skip in range(0, 2 if n >= 5 else 1):
            size = n+skip
            for tail in range(3 if n >= 5 else 2):
                end = len(phones)-tail
                if end < size:
                    continue
                part = phones[end-size:end]
                if skip:
                    if not any(part[:j]+part[j+1:] == key for j in range(1,n)):
                        continue
                elif part != key:
                    continue
                if any(r[j:j+n] == key or r[j:j+size] == part for r in rivals for j in range(len(r)-n+1)):
                    continue
                return n
    return None


def distinct_opening(heard, following, rivals):
    """Use vowels only as corroboration for a short, otherwise exact opening."""
    opening = sounds(following)[:5]
    if len(opening) != 5 or sum(ord(ch) - 65 < len(CONSONANTS) for ch in opening) < 3:
        return False
    # Allow a little trailing audio, but never trigger on old words in the window.
    return opening in sounds(heard)[-8:] and not any(opening in sounds(text) for text in rivals)


def sung_syllables(matcher,index,heard):
    """Recover a masked attack or missing conjunct from a long vowel-aware prefix."""
    text = "".join(matcher.verses[index+1])
    rivals = ["".join(matcher.verses[j]) for j in matcher.nearby(index) if j != index+1]
    other = [sounds(s.replace("्ह","")) for s in (*rivals,*SUNG_HOLDS)]
    other.extend(sounds(s) for s in (*rivals,*SUNG_HOLDS))
    audio = sounds(heard)
    for variant in {sounds(text),sounds(text.replace("्ह",""))}:
        for offset in (0,1):
            key = variant[offset:offset+6+offset]
            if len(key)<6+offset or key not in audio[-len(key)-2:]:
                continue
            voiced = [p for p in key if ord(p)-65<len(CONSONANTS)]
            if len(voiced)<3 or len(set(voiced))<2 or len(key)-len(voiced)<2:
                continue
            if any(key in s or key[1:] in s or key[:-1] in s for s in other):
                continue
            return Match(matcher.ids[index],matcher.ids[index+1],len(key),0,None,"sung_syllables")
    return None


def supports_short_cue(match, heard, next_text):
    """Weak evidence needs an opening, not a familiar word deep in the verse."""
    if match.cue=="timed_return" and match.score==3:
        # A three-consonant collision can occur within an unrelated chant.
        # Require vowel agreement on two syllables of the same observed run.
        opening = tagged_phones(next_text)[:3]
        observed = tagged_phones(heard)
        for start in range(max(0,len(observed)-4),len(observed)-2):
            pairs = list(zip(opening,observed[start:start+3]))
            if all(a[0]==b[0] for a,b in pairs) and sum(a==b and bool(a[1]) for a,b in pairs)>=2:
                return True
        return False
    if match.cue=="next_block" and match.score<3.65:
        head = consonants(next_text)[:7]
        heard = consonants(heard)[-8:]
        return any(heard[j:j+3]==head[k:k+3] for j in range(len(heard)-2)
                   for k in range(len(head)-2))
    return True


def alignment_endpoints(evidence, target):
    """Score the most recent acoustic suffix at each position in a printed block.

    Allow an unmatched sound in either sequence, e.g. at a sung vowel or a
    repeated syllable. Every candidate competes on the same incoming frames.
    """
    previous = [0.0] * (len(target) + 1)
    for probabilities in evidence:
        current = [0.0]
        for i, group in enumerate(target):
            reward = 2.0 * probabilities[group] - 1.0
            current.append(max(0.0, previous[i] + reward, previous[i+1] - 0.8, current[i] - 0.8))
        previous = current
    return previous


def alignment_score(evidence, target):
    return max(alignment_endpoints(evidence, target))


def chaupai_ending(matcher, index, evidence, text, endpoints, scores):
    """Only accept a distinct match at the very end of the active block."""
    passage_id = matcher.ids[index]
    if matcher.steps[passage_id]["form"] != "चौपाई" or len(text) < 5 or len(evidence) < 5:
        return None
    # Exclude incomplete endings. If a breath obscures the penultimate
    # consonant, require more support from the preceding phrase.
    if evidence[-1][text[-1]] < 0.65:
        return None
    threshold = 4.0 if evidence[-2][text[-2]] >= 0.65 else 4.75
    ending = endpoints[-1]
    if ending < threshold:
        return None
    rival = max(max(endpoints[:-1]), max(scores.values()))
    if ending - rival < 1.45:
        return None
    return Match(passage_id, matcher.ids[index + 1], round(ending, 3), round(rival, 3), None, "chaupai_end")


def edge_score(evidence, target):
    """Compare from a fixed boundary, consuming every observed sound in order."""
    previous = [-0.85 * i for i in range(len(target) + 1)]
    for peak in evidence:
        # Breath between sung syllables often produces an extra aspirate.
        skip = 0.35 if peak[GROUP["ह"]] > 0.5 else 0.85
        current = [previous[0] - skip]
        for i, group in enumerate(target):
            p = peak[group]
            reward = 0.5 + 0.5 * p if p >= 0.45 and p == max(peak) else -0.85
            current.append(max(previous[i] + reward, previous[i+1] - skip, current[i] - 0.85))
        previous = current
    return max(previous)


def opening_score(evidence, text):
    # A medial r in a consonant cluster may disappear in sung pronunciation.
    full = edge_score(evidence, consonants(text)[:8])
    if "्र" in text[:14]:
        full = max(full, edge_score(evidence, consonants(text.replace("्र", ""))[:8]) - 0.1)
    # य / ज and व / ब vary in sung Awadhi. The latter already share a
    # projection. Charge a small cost for the former and score rivals too.
    for old, new in (("य", "ज"), ("ज", "य")):
        if old in text[:12]:
            variant = consonants(text.replace(old, new, 1))[:8]
            full = max(full, edge_score(evidence, variant) - .32)
    return full


def boundary_score(evidence, current, following, rivals):
    """Require a distinctive opening plus support from the previous ending.

    Only a confirmed opening can skip the short delay for an ending alone.
    Compare alternative openings including a repeat.
    """
    best = 0.0
    for split in range(len(evidence) - 1):
        opening = opening_score(evidence[split:], following)
        if opening < 1.35:
            continue
        ending = min(2.55, edge_score(evidence[:split][::-1], current[-7:][::-1])) if split else 0
        if ending < 0.75:
            ending = 0
        if ending + opening < (3.7 if ending else 4.35):
            continue
        if any(opening_score(evidence[split:], rival) > opening - 1.0 for rival in rivals):
            continue
        best = max(best, ending + opening)
    return best


def voice_onset(np, window):
    """Return the 20 ms onset bin after a sufficiently quiet lead-in."""
    if window is None or window.duration < 1.1:
        return None
    pcm = np.frombuffer(window.pcm, dtype="<i2")
    size = max(1, round(window.rate / 50)) * window.channels
    frames = pcm[:len(pcm)//size * size].reshape(-1, size).astype("float32")
    power = (frames ** 2).mean(axis=1)
    if len(power) <= 18:
        return None
    floor = float(power[:18].mean())
    if power[18:].mean() < max(QUIET_RMS ** 2, 12 * floor):
        return None
    loud = power > max(QUIET_RMS ** 2, 8 * floor)
    onsets = np.flatnonzero(loud[:-2] & loud[1:-1] & loud[2:])
    return int(onsets[0]) if len(onsets) and onsets[0] >= 17 else None


def resumed_opening(np, window, starts, evidence, following, rivals):
    """After a quiet lead-in the previous verse ending is inaudible.

    Use a new onset only if the opening beats *all* nearby openings. Later
    checks still compare it with interior words, including repeated phrases.
    Never use elapsed silence itself as evidence of a change of passage.
    """
    onset = voice_onset(np, window)
    if onset is None or window.duration - onset / 50 < 0.7:
        return 0.0
    start = int(np.searchsorted(starts, onset - 4))
    fresh = evidence[start:]
    if len(fresh) < 4 or starts[start] > onset + 16:
        return 0.0
    score = opening_score(fresh, following)
    if score < 3.65 or any(opening_score(fresh, line) > score - 1.45 for line in rivals):
        return 0.0
    return score


def model_threads():
    """CPU threads for the Hindi model; set PAATH_MODEL_THREADS to tune on the event PC."""
    try:
        chosen = int(os.environ.get("PAATH_MODEL_THREADS", ""))
    except ValueError:
        chosen = 0
    return chosen if chosen > 0 else min(8, os.cpu_count() or 4)


class HindiAlignment:
    name = "IndicWav2Vec Hindi CTC · V3"
    window_seconds = 1.6
    hop_seconds = 0.32
    min_seconds = 0.8
    smooth_input = True
    # Minimum score at a clear opening, elsewhere, and lead over rivals.
    thresholds = (3.65,4.8,1.45)
    sensitive_thresholds = (2.7,2.7,.60)

    def __init__(self, directory=MODEL_DIR, prediction="guarded", timed_fallback=False):
        self.directory = directory
        self.session = None
        self.prediction = prediction
        self.timed_fallback = prediction in EVENT_MODES and timed_fallback
        if prediction in EVENT_MODES:
            self.name += " · " + prediction.replace("_", " ").title()
        if prediction == "paced":
            self.name += " · early endings"
        if prediction == "alternating":
            self.name += " · alternating singers"
        if prediction == "sensitive":
            self.name += " · sensitive"
            self.thresholds = self.sensitive_thresholds

    def prepare_vocabulary(self, np):
        vocab = json.loads((self.directory / "vocab.json").read_text(encoding="utf-8"))
        self.tokens = {value: key for key, value in vocab.items()}
        self.projection = np.zeros((len(vocab), len(CONSONANTS)), dtype="float32")
        for ch, group in GROUP.items():
            self.projection[vocab[ch], group] = 1

    def check(self):
        if self.session is not None:
            return
        try:
            import numpy as np
            import onnxruntime as ort
            self.np = np
            self.prepare_vocabulary(np)
            options = ort.SessionOptions()
            options.intra_op_num_threads = model_threads()
            options.inter_op_num_threads = 1
            # By default ONNX Runtime's worker threads keep spinning at full
            # speed between analyses. Over a 24-hour Paath that is wasted heat
            # and fan noise for almost no speed gain, so let them sleep.
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            options.add_session_config_entry("session.inter_op.allow_spinning", "0")
            self.session = ort.InferenceSession(str(self.directory / "model_quantized.onnx"),
                                               sess_options=options, providers=["CPUExecutionProvider"])
        except Exception as error:
            raise AudioError("Hindi alignment could not load. Check the audio setup in README.md.") from error

    def emissions(self, window):
        np = self.np
        samples = mono_samples(np, window)[-round(self.window_seconds * RATE):]
        samples = reduce_backing(np, samples)
        # Mild high-frequency attenuation for noisy microphone inputs, without
        # suppressing the quiet consonants that distinguish a sung opening.
        if self.smooth_input:
            samples = np.convolve(samples, np.array([0.15, 0.70, 0.15], dtype="float32"), "same")
        samples = (samples - samples.mean()) / np.sqrt(samples.var() + 1e-7)
        try:
            return self.session.run(None, {"input_values": samples.reshape(1, -1)})[0][0]
        except Exception as error:
            raise AudioError("The local alignment model could not process this input.") from error

    def assess(self, matcher, passage_id, window):
        return self.stream().assess(matcher, passage_id, window)

    def stream(self):
        return AlignmentStream(self)

    def faint_voice(self, window):
        np = self.np
        data = mono_samples(np, window.trailing(.4))
        if self.prediction == "very_aggressive" and voiced(pitch_frames(np,data,window.end)):
            return True
        rms = np.sqrt(np.mean(data[:len(data)//320*320].reshape(-1, 320)**2, axis=1))
        return bool(len(rms) >= 5 and np.percentile(rms, 85) > 2.4 * np.percentile(rms, 15))

    def onset_delay(self, window):
        # A forward pass on a fraction of a syllable can tie up the CPU when
        # the first distinctive words arrive. Take a fresh window at ~1 s.
        onset = voice_onset(self.np, window)
        if onset is not None:
            voiced = window.duration - onset / 50
            if voiced < self.min_seconds:
                return 1.0 - voiced
        return 0

    def decode(self, logits):
        np = self.np
        probs = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs /= probs.sum(axis=1, keepdims=True)
        groups = probs @ self.projection
        # Collapse sustained CTC peaks. The blank and vowel frames separate consonants.
        ids = probs.argmax(axis=1)
        peaks = np.flatnonzero((ids > 3) & (ids != np.r_[-1, ids[:-1]]))
        heard = "".join(self.tokens[i] for i in ids[peaks]).replace("|", " ").strip()
        active = groups.max(axis=1) >= 0.45
        groups_heard = np.where(active, groups.argmax(axis=1), -1)
        starts = np.flatnonzero(active & (groups_heard != np.r_[-1, groups_heard[:-1]]))
        stops = np.flatnonzero(active & (groups_heard != np.r_[groups_heard[1:], -1])) + 1
        if not len(starts) or len(logits) - stops[-1] > 27:
            return heard, [], []
        evidence = [groups[a:b].max(axis=0).tolist() for a, b in zip(starts, stops)]
        return heard, starts, evidence

    def score_frames(self, matcher, passage_id, logits, *, require_boundary=False, window=None, decoded=None,
                     limits=None):
        if matcher.availability(passage_id) != "ready":
            return None, False, ""
        np = self.np
        heard, starts, evidence = decoded or self.decode(logits)
        if len(evidence) < 4:
            return None, False, heard
        index = matcher.indices[passage_id]
        nearby = matcher.nearby(index)
        lines = {i: "".join(matcher.verses[i]) for i in nearby}
        texts = {i: consonants(line) for i, line in lines.items()}
        current = alignment_endpoints(evidence, texts[index])
        scores = {i: alignment_score(evidence, text) for i, text in texts.items() if i != index}
        ending = chaupai_ending(matcher, index, evidence, texts[index], current, scores)
        scores[index] = max(current)
        target = scores.pop(index + 1)
        if target < 5.05:
            target = alignment_score(evidence, texts[index + 1][:16])
        other = max(scores.values())
        boundary = 0.0
        rivals = [lines[i] for i in scores if lines[i]]
        doha = matcher.steps[passage_id]["form"] == "दोहा"
        if doha or matcher.steps[matcher.ids[index+1]]["form"] == "दोहा":
            rivals.extend(HOLDS)
            hold = max(alignment_score(evidence, consonants(line)) for line in HOLDS)
            if hold >= 3.5 and hold > max(target, other):
                return None, True, heard
            other = max(other, hold)
        if not doha:
            boundary = boundary_score(evidence, texts[index], lines[index + 1], rivals)
            if not boundary and not require_boundary:
                boundary = resumed_opening(np, window, starts, evidence, lines[index + 1], rivals)
        if require_boundary and not boundary:
            return ending, False, heard
        exact = distinct_opening(heard, lines[index + 1], rivals)
        target = max(target, boundary, 4.0 if exact else 0.0)
        # An interior match is much easier to find by chance than the exact
        # opening. Require another matching sound without boundary evidence.
        opening_min, interior_min, margin = limits or self.thresholds
        if target < (opening_min if boundary or exact else interior_min) or target - other < margin:
            return ending, False, heard
        return Match(passage_id, matcher.ids[index + 1], round(target, 3), round(other, 3),
                     words_used=None), False, heard


class AlignmentStream:
    """Causal CTC history for exactly one uninterrupted operator position.

    Retain stable interior frames and replace the uncertain right edge on each
    pass. No timestamps from a cue sheet, tempo clock or playback reference.
    """

    def __init__(self, model):
        self.model = model
        self.clear()

    def clear(self):
        self.tune = TuneTracker() if self.model.prediction=="very_aggressive" else None
        self.timing = TurnTiming()
        self.estimate_sent = False
        self.timing_id = None
        self.input_quality = None
        self.stage = "listening"
        self.break_audio()

    def break_audio(self):
        """Drop all acoustic history at a silent interval or a microphone change."""
        self.previous = None
        self.progress = None
        self.progress_at = None
        self.reading_progress = None
        self.reading_at = None
        self.ending = False
        self.armed_at = None
        self.approach = []
        self.recovery = None
        self.candidate = None

    def change_input(self):
        # The microphones share a clock, but never splice their words or pitch.
        self.break_audio()
        if self.tune is not None:
            self.tune = TuneTracker()

    def join(self, passage_id, window, current):
        frames = current
        if self.previous:
            old_id, end, old = self.previous
            gap = window.end - end
            overlap = len(current) - round(gap * 50)
            if old_id != passage_id or gap <= 0 or gap > 2:
                self.clear()
            elif overlap < 12 or gap > 1.1:
                # A slow but still valid decode can leave too little overlap
                # for a seam. Keep the pace learned from earlier words.
                self.change_input()
            else:
                # Center the seam in the shared region, never duplicate a phone.
                overlap = min(len(old), overlap)
                cut = overlap // 2
                frames = self.model.np.vstack((old[:len(old) - overlap + cut], current[cut:]))[-155:]
        self.previous = passage_id, window.end, frames
        return frames

    def track(self, matcher, index, evidence, now):
        """Locate a distinct recent sound sequence, allowing the reader to go back."""
        if self.progress_at is not None and now - self.progress_at > 2.4:
            self.progress = self.progress_at = None
        if len(evidence) < 4:
            return
        target = consonants("".join(matcher.verses[index]))
        row = alignment_endpoints(evidence, target)
        best = max(row)
        if best < 3.25:
            return
        pos = row.index(best)
        rival = max((v for j, v in enumerate(row) if abs(j-pos) > 2), default=0)
        if best - rival < 1.0:
            return
        if any(alignment_score(evidence, consonants("".join(matcher.verses[j]))) > best - .65
               for j in matcher.nearby(index) if j != index):
            return
        self.progress = round(100 * pos / len(target))
        self.progress_at = now
        if self.model.timed_fallback or self.model.prediction in ("alternating","balanced",*FAST_MODES):
            lines = matcher.steps[matcher.ids[index]]["lines"]
            if len(lines) == 2 and matcher.steps[matcher.ids[index+1]]["form"] == "चौपाई":
                split = len(consonants(PRINTED_PREFIX.sub("",lines[0])))
                if 0 < split < len(target):
                    position = (pos/split if pos <= split else 1+(pos-split)/(len(target)-split))/2
                    self.timing.add(now,position)
        if self.progress < 80:
            self.armed_at = None
            self.approach.clear()
        elif self.progress < 100:
            if self.approach and self.progress < self.approach[-1][1] - 4:
                self.approach.clear()
            self.approach = (self.approach + [(now, self.progress)])[-6:]

    def locate(self, matcher, index, evidence, now):
        """Where in a दोहा the recent sound fits, for the TV highlight only.

        Uses the same test as track() but never touches the state that Auto
        and Suggest decide with.
        """
        target = consonants("".join(matcher.verses[index]))
        if len(evidence) < 4 or not target:
            return
        row = alignment_endpoints(evidence, target)
        best = max(row)
        pos = row.index(best)
        rival = max((v for j, v in enumerate(row) if abs(j - pos) > 2), default=0)
        if best < 3.25 or best - rival < 1.0:
            return
        if any(alignment_score(evidence, consonants("".join(matcher.verses[j]))) > best - .65
               for j in matcher.nearby(index) if j != index):
            return
        self.reading_progress, self.reading_at = pos / len(target), now

    def approaching_end(self, matcher, index, now):
        """Look for a progressing phrase, never predict through a possible refrain."""
        if matcher.steps[matcher.ids[index+1]]["form"] != "चौपाई":
            return False
        recent = [pos for t, pos in self.approach if .18 < now - t < 3]
        return (len(recent) >= 2 and recent[-1] >= 90 and recent[-1] - recent[0] >= 4
                and now - self.approach[-1][0] <= 1.5 and self.armed_at is None)

    def confirm(self, matcher, index, decoded, window):
        """A prediction shortens the opening required, never advances on time alone."""
        if not self.progress or self.progress < 78 or window.end - self.progress_at > 1.9:
            return None
        _, starts, peaks = decoded
        current = consonants("".join(matcher.verses[index]))
        following = "".join(matcher.verses[index+1])
        rivals = ["".join(matcher.verses[i]) for i in matcher.nearby(index) if i != index+1]
        rivals.extend(HOLDS)
        printed = matcher.steps[matcher.ids[index]]["lines"]
        rivals.extend(part for line in printed for part in PRINTED_PREFIX.sub("", line).split("।") if part)
        for n in (4, 3, 2):
            if len(peaks) < n:
                continue
            fresh = peaks[-n:]
            onset = window.start + int(starts[-n])/50
            if window.end - onset > 1.25:
                continue
            armed = self.armed_at is not None and -.18 <= onset - self.armed_at <= 1.1
            located = self.progress == 100 and -.16 <= onset - self.progress_at <= .9
            tail = edge_score(peaks[:-n][::-1][:6], current[-7:][::-1])
            if not (armed or (located and n >= 3)) and (tail < 1.7 or self.progress < 85):
                continue
            score = opening_score(fresh, following)
            if score < n - .48:
                continue
            other = max(opening_score(fresh, text) for text in rivals)
            # Reject a restart anywhere in this block, or another राम.
            if score - other < .95 or alignment_score(fresh, current) >= score - .55:
                continue
            return Match(matcher.ids[index], matcher.ids[index+1], round(score, 3),
                         round(other, 3), None, "confirmed_opening")
        return None

    def deadline(self, matcher, passage_id, now):
        if (not self.model.timed_fallback or self.recovery or self.estimate_sent
                or self.timing_id!=passage_id or matcher.availability(passage_id)!="ready"):
            return None
        i = matcher.indices[passage_id]
        current = matcher.steps[passage_id]
        following = matcher.steps[matcher.ids[i+1]]
        if (current["form"]!="चौपाई" or len(current["lines"])!=2
                or following["form"]!="चौपाई" or current.get("kand")!=following.get("kand")):
            return None
        return self.timing.forecast(now)

    def estimate(self, matcher, passage_id, now):
        deadline = self.deadline(matcher,passage_id,now)
        if deadline is None or now<deadline:
            return None
        self.estimate_sent = True
        return Match(passage_id,matcher.ids[matcher.indices[passage_id]+1],0,0,None,"estimated")

    def limits(self, matcher, index, now):
        mode = self.model.prediction
        if mode not in EVENT_MODES:
            return None
        self.stage = "listening"
        if mode == "safe" or (self.input_quality is not None and self.input_quality < .24):
            self.stage = "strong match"
            return self.model.thresholds
        # A doha can be followed by a refrain of arbitrary length. Only words
        # can earn this move, never a clock prediction.
        doha = matcher.steps[matcher.ids[index]]["form"]=="दोहा"
        progress = self.progress if self.progress_at is not None and now-self.progress_at <= 2.4 else 0
        near = not doha and self.timing.near(now)
        late = not doha and self.timing.due is not None and 2.1 < now-self.timing.due <= 4
        aggressive = mode in FAST_MODES
        if near or late or progress>=90:
            self.stage = "overdue" if late else "near return"
            return (2.3,2.45,.40) if aggressive else (2.7,2.7,.60)
        if progress>=75:
            self.stage = "closing line"
            return (2.7,2.7,.6) if aggressive else (3.0,3.6,.85)
        if progress>=50 or doha:
            self.stage = "opening check" if doha else "second line"
            return (2.8,3.0,.7) if aggressive else (3.2,3.85,1.0)
        return (3.1,3.8,.90) if aggressive else self.model.thresholds

    def look_ahead(self, matcher, index, evidence, now):
        """Two separate, progressing matches can suggest a correction. Never skip automatically."""
        if self.recovery and now-self.recovery[1]>3:
            self.recovery = None
        if len(evidence)<5:
            return
        scores = {}
        for j in matcher.nearby(index):
            row = alignment_endpoints(evidence,consonants("".join(matcher.verses[j])))
            scores[j] = max(row),row.index(max(row))
        j = max(scores,key=lambda k:scores[k][0])
        score,pos = scores[j]
        if j<=index+1:
            if score>=4:
                self.candidate = self.recovery = None
            return
        if score<4.25 or any(matcher.availability(matcher.ids[k])!="ready" for k in range(index,j)):
            return
        other = max(s for k,(s,_) in scores.items() if k!=j)
        hold = max(alignment_score(evidence,consonants(s)) for s in SUNG_HOLDS)
        if score-max(hold,other)<1.45:
            return
        if self.candidate:
            old,at,prior = self.candidate
            if old==j and 0 < now-at <= 3:
                if now-at >= .5 and pos>=prior+2:
                    self.recovery = (matcher.ids[j],now)
                return
        self.candidate = (j,now,pos)

    def assess(self, matcher, passage_id, window):
        if matcher.availability(passage_id) != "ready":
            self.clear()
            return None, False, ""
        if self.timing_id is not None and self.timing_id != passage_id:
            self.clear()
        self.timing_id = passage_id
        if window.duration < self.model.min_seconds:
            self.break_audio()
            return None, False, ""
        current = self.model.emissions(window)
        frames = self.join(passage_id, window, current)
        if self.model.timed_fallback or self.tune:
            self.timing.voice(window.end)
        decoded = self.model.decode(current)
        index = matcher.indices[passage_id]
        limits = self.limits(matcher,index,window.end)
        direct, hold, heard = self.model.score_frames(matcher, passage_id, current, window=window,
                                                      decoded=decoded,limits=limits)
        history = decoded if frames is current else self.model.decode(frames)
        if not hold and (not direct or direct.cue == "chaupai_end") and frames is not current:
            joined, hold, _ = self.model.score_frames(matcher, passage_id, frames, decoded=history,limits=limits)
            direct = joined or direct
        self.ending = False
        if hold:
            self.clear()
            return None, True, heard
        if matcher.steps[passage_id]["form"] == "चौपाई":
            self.ending = bool(direct and direct.cue == "chaupai_end")
            if self.ending and self.model.prediction != "ending":
                if self.model.prediction == "paced" and self.approaching_end(matcher, index, window.end):
                    direct = Match(direct.from_id, direct.passage_id, direct.score, direct.other_score,
                                   None, "paced_end")
                elif (self.model.prediction in ("alternating",*FAST_MODES) and self.timing.due is not None
                      and not self.timing.repeated and (self.input_quality is None or self.input_quality >= .24)
                      and -.5 <= self.timing.due-window.end <= 1.15
                      and self.approaching_end(matcher,index,window.end)):
                    direct = Match(direct.from_id,direct.passage_id,direct.score,direct.other_score,
                                   None,"timed_end")
                else:
                    direct = None
            if direct is None and self.model.prediction in ("guarded", "paced", "alternating", "sensitive",*EVENT_MODES):
                direct = self.confirm(matcher, index, decoded, window)
            self.track(matcher, index, history[2], window.end)
            if self.ending:
                self.armed_at = window.end
                self.progress_at, self.progress = window.end, 100
        elif matcher.steps[passage_id]["form"] == "दोहा":
            self.locate(matcher, index, history[2], window.end)
        if self.model.prediction in EVENT_MODES and direct and direct.score<4.8:
            # Include chants throughout the book, even between two chaupais.
            chant = max(alignment_score(decoded[2],consonants(s)) for s in SUNG_HOLDS)
            if chant >= 2.65 and chant >= direct.score-.3:
                self.clear()
                return None,True,heard
        if self.model.prediction in ("alternating","balanced",*FAST_MODES):
            phones = consonants(heard)
            if len(phones) >= 4 and any(phones[-4:] == line[i:i+4] for line in map(consonants,SUNG_HOLDS)
                                         for i in range(len(line)-3)):
                # कटि भारी and संकट भारी share the same last four groups.
                # A much longer distinctive passage can disambiguate the suffix.
                if (not direct or self.model.prediction=="alternating" or direct.score<6
                        or direct.score < max(alignment_score(history[2],consonants(s)) for s in SUNG_HOLDS)+2):
                    self.clear()
                    return None, True, heard
            usable = self.input_quality is None or self.input_quality >= .24
            if direct is None and usable:
                direct = sung_opening(matcher,index,heard,self.timing.near(window.end))
            if direct is None and usable and self.model.prediction in FAST_MODES:
                direct = sung_syllables(matcher,index,heard)
            if direct is None and usable and self.timing.returning(window.end):
                direct = after_missing_line(matcher,index,heard)
        if self.model.prediction in EVENT_MODES:
            if (direct and self.model.prediction=="balanced"
                    and not supports_short_cue(direct,heard,"".join(matcher.verses[index+1]))):
                direct = None
            if direct:
                self.candidate = self.recovery = None
            else:
                self.look_ahead(matcher,index,history[2],window.end)
                if self.tune and not self.recovery and not self.estimate_sent:
                    direct = self.tune_match(matcher,index,window,heard,decoded[2])
        return direct, False, heard

    def tune_match(self, matcher, index, window, heard, evidence):
        current, following = matcher.ids[index:index+2]
        step, target = matcher.steps[current], matcher.steps[following]
        if (step["form"]!="चौपाई" or len(step["lines"])!=2 or target["form"]!="चौपाई"
                or target.get("kand")!=step.get("kand") or self.timing.paused or self.timing.repeated):
            return None
        np = self.model.np
        cue = self.tune.observe(np,mono_samples(np,window),window.end,self.timing)
        if not cue:
            return None
        if any(alignment_score(evidence,consonants(line))>=2.65 for line in SUNG_HOLDS):
            return None
        tail = sounds(heard)[-7:]
        if tail.endswith(sounds("राम")):
            return None
        if len(tail)>=4 and any(tail[-4:] in sounds(line) for line in SUNG_HOLDS):
            return None
        if len(tail)>=5 and any(tail[-5:] in sounds(PRINTED_PREFIX.sub("",line))[:12] for line in step["lines"]):
            return None
        if cue=="turn":
            # A melodic turn alone could be the other singer taking the
            # second line. Require a short, distinctive opening as well.
            key = sounds("".join(matcher.verses[index+1]))[:5]
            if len(key)<5 or window.end-self.tune.start<4:
                return None
            if key not in tail:
                # The initial consonant is often lost at the microphone.
                key = key[1:]
                if (key not in tail or len(set(key))<4
                        or sum(ord(c)-65<len(CONSONANTS) for c in key)!=2):
                    return None
            if len(set(key))<3:
                return None
            rivals = ["".join(matcher.verses[i]) for i in matcher.nearby(index) if i!=index+1]
            if any(key in sounds(line) for line in (*rivals,*SUNG_HOLDS)):
                return None
            cue = "tune_opening"
        self.stage = "melody"
        self.estimate_sent = True
        return Match(current,following,0,0,None,cue)
