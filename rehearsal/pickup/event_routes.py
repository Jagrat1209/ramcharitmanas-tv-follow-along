"""Compare simultaneous feed selection on edited copies, never system microphones."""
import wave

from event_compare import CACHE, CLIPS, load, np, HERE, run, json, sha256, HindiAlignment
from audio_input import AudioWindow, is_quiet
from routing import MicBank, Feed, read


def load_cached(key):
    _,_,windows=load(CLIPS[key])
    with np.load(CACHE/(key+".npz")) as cache:
        assert cache["digest"] == sha256(CLIPS[key])
        return windows,cache["frames"]


def main():
    engine = HindiAlignment()
    engine.np = np
    windows,known = {},{}
    for key in ("A","gap","other"):
        windows[key],known[key] = load_cached(key)
    sources = {}
    # Include the prefix and the end beyond the last hop for continuation checks.
    for key in windows:
        with wave.open(str(CLIPS[key]),"rb") as f:
            sources[key]=f.readframes(f.getnframes())
    sources["room"] = read("simulated/reader-strong.wav").tobytes()
    reports = {}
    room_cache = {}
    for name,feeds in {"combined":{"primary":"A","room":"room"},
                       "drop":{"primary":"gap","room":"room"},
                       "three":{"primary":"gap","pickup":"other","room":"room"}}.items():
        frames,routes,selected = [],[],[]
        arrays = {role:np.frombuffer(sources[source],"<i2") for role,source in feeds.items()}
        with MicBank(arrays,None,Feed) as bank:
            for i,w in enumerate(windows["gap"]):
                for device in bank.mics.values():
                    device.i = round(w.end*16000)
                pick = bank.window(0)
                key = feeds[bank.selected]
                chosen = AudioWindow(pick.pcm,16000,1,w.end)
                selected.append(key)
                routes.append((chosen,bank.quality,bank.switched,sources[key]))
                if key in known:
                    assert chosen.pcm == windows[key][i].pcm
                    frames.append(known[key][i])
                else:
                    if i not in room_cache:
                        engine.check()
                        room_cache[i] = (np.zeros_like(known["gap"][0]) if is_quiet(engine,chosen,chosen.level())
                                         else engine.emissions(chosen))
                    frames.append(room_cache[i])
        # The same two transition marks and duration in every scenario.
        result = run(CLIPS["gap"],frames,"balanced",routes)
        result["selected"] = {key:selected.count(key) for key in feeds.values()}
        result["switches"] = sum(r[2] for r in routes)
        reports[name] = result
        r = result["report"]
        print(name,result["selected"],r["within_2s"],r["late"],r["false_advances"])
    (HERE/"event-routes.json").write_text(json.dumps(reports,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
