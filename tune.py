"""Causal sung phrase detection. Input is unfiltered mono PCM scaled to +/-1 at 16 kHz."""
from statistics import median


def pitch_frames(np, samples, end):
    """50 ms normalized autocorrelation, 40 ms hop. Prefer the shortest strong period."""
    count = (len(samples)-800)//640+1
    if count <= 0:
        return []
    data = np.lib.stride_tricks.sliding_window_view(samples[::-1],800)[::640][::-1,::-1]
    # Decimate by two, retaining the low harmonics.
    x = (data[:,::2]+data[:,1::2])*.5
    x = x - x.mean(axis=1, keepdims=True)
    energy = np.cumsum(x*x,axis=1)
    level = np.sqrt(energy[:,-1]/400)*32768
    corr = np.fft.irfft(abs(np.fft.rfft(x,1024))**2,1024)[:,:110]
    # Normalize by energy in the overlapping portions, accounting for note attacks.
    norm = energy[:,::-1][:,:110]+energy[:,[-1]]-np.pad(energy[:,:109],((0,0),(1,0)))
    corr *= 2 / np.maximum(norm,1e-10)
    peaks = corr[:,18:109]
    peaks = np.where((peaks>corr[:,17:108]) & (peaks>=corr[:,19:110]),peaks,0)
    good = peaks >= np.maximum(.57,.89*peaks.max(axis=1,keepdims=True))
    lag = good.argmax(axis=1)+18
    rows = np.arange(count)
    left,center,right = (corr[rows,lag+i] for i in (-1,0,1))
    shift = np.clip(.5*(right-left)/np.maximum(2*center-left-right,1e-7),-.5,.5)
    semitones = 12*np.log2(8000/(lag+shift)/100)
    valid = good.any(axis=1) & (level>=18)
    return [(end-.04*(count-i-1),float(level[i]),float(semitones[i]) if valid[i] else None)
            for i in range(count)]


def voiced(frames):
    pitches = [p for _,_,p in frames if p is not None]
    if len(pitches) < max(5,.55*len(frames)):
        return False
    # At least one held note, but a stationary drone is insufficient.
    return sum(abs(a-b)<1.4 for a,b in zip(pitches,pitches[1:])) >= .56*(len(pitches)-1)


def contour(frames):
    """Three successive notes relative to the end of the phrase."""
    notes = []
    for i in (0,5,10):
        sample = [p for _,_,p in frames[i:i+5] if p is not None]
        if len(sample)<3:
            return None
        notes.append(median(sample))
    if not 1.2 <= max(notes)-min(notes) <= 10:
        return None
    return tuple(x-notes[-1] for x in notes)


class TuneTracker:
    """Keep musical turns from this block only. Never mix different microphones."""
    def __init__(self):
        self.start = self.last = None
        self.turns = []
        self.frames = []

    def observe(self, np, samples, now, timing):
        if self.last is None or not 0 < now-self.last <= 2:
            self.start = now-len(samples)/16000
            self.turns.clear()
            self.frames.clear()
        self.last = now
        frames = pitch_frames(np,samples,now)
        if not frames:
            return None
        # Onset detection can wait for most of a second after a breath.
        # Keep the preceding singer's last notes across overlapping windows.
        if self.frames and frames[0][0]-self.frames[-1][0] < .12:
            frames = [f for f in self.frames if now-2.6<f[0]<frames[0][0]-.02]+frames
        self.frames = frames
        for i in range(len(frames)-7,max(6,len(frames)-30),-1):
            at,level,pitch = frames[i]
            if pitch is None:
                continue
            # A short breath or a step between sustained notes, with real
            # pitch movement on at least one side of the transition.
            new = frames[i:i+10]
            if not voiced(new):
                continue
            j = i
            while j and (frames[j-1][2] is None or frames[j-1][1]<level*.16):
                j -= 1
            old = frames[max(0,j-10):j]
            if not voiced(old):
                continue
            before,after = ([p for _,_,p in side if p is not None] for side in (old,new))
            step = abs(median(before)-median(after))
            if i-j<3 and (step<4 or abs(before[-1]-pitch)<3):
                continue
            if max(abs(median(s[:3])-median(s[-3:])) for s in (before,after)) < .8 and step < 2:
                continue
            if max(v for _,v,_ in new)<1.3*min(v for _,v,_ in new) and step<2:
                continue
            # A fresh return can replace the missing next words near an
            # independently located closing line. No elapsed-time trigger.
            # A wordless return needs a real separation, a sustained pitch
            # on both sides and either a large register change or a falling
            # cadence with the next singer picking up near its final note.
            descent = median(before[:3])-median(before[-3:])
            landing = abs(median(after[:3])-median(before[-3:]))
            separated = (now-at>=.31 and i-j>=4 and len(before)>=7 and len(after)>=6
                         and (step>=5 or (descent>=1.5 and landing<=1.8)))
            if separated and timing.points:
                last,pos = timing.points[-1]
                if (pos>=.84 and 0<at-last<3.5 and timing.due is not None
                        and -.35 <= at-timing.due <= 2.2):
                    return "tune_return"
            # When words disappear, compare the melodic ending with the
            # first line, allowing transposition between different singers.
            shape = contour(frames[j-15:j]) if j>=15 else None
            if shape and timing.recent and i-j>=3:
                half = median(timing.recent)/2
                for t,first in self.turns:
                    if (.87*half <= at-t <= 1.15*half and 1.55*half <= at-self.start <= 2.18*half
                            and max(abs(x-y) for x,y in zip(first,shape)) < 1.1):
                        return "tune_pair"
                if .55*half <= at-self.start <= 1.2*half and all(abs(at-t)>.2 for t,_ in self.turns):
                    self.turns.append((at,shape))
            return "turn"
        return None

