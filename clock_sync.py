from collections import deque
from dataclasses import dataclass

#!RTT computes the 

def compute_rtt(t1: int, t2: int, t3: int, t4: int) -> int:
    return (t4 - t1) - (t3 - t2)


#! computes the difference between the master clock and client's clock

def compute_offset(t1: int, t2: int, t3: int, t4: int) -> int:
    return ((t2 - t1) + (t3 - t4)) // 2


#!1)converts the time from  clients clock to master clock

def server_to_local(server_us: int, offset_us: int) -> int:
    return server_us - offset_us

#!2)convert the time from the master clock to clients clock

def local_to_server(local_us: int, offset_us: int) -> int:
    return local_us + offset_us

#?------------------------------------------------------------------------------
# the client saves one syncSample per round 
#so RTT and offset can be cal. each round and get the best sample and be in sync

@dataclass
class SyncSample: #zy box that holds 4 timestamps: t1, t2, t3, t4

    t1: int   #* client watch when it sends the request to the server
    t2: int   #* server watch when it receives the request from the client
    t3: int   #* server watch when it sends the response to the client
    t4: int   #* client watch when it receives the response from the server

    @property #make them behave like variables, but they are actually computed on the fly
    def rtt_us(self) -> int:
        return compute_rtt(self.t1, self.t2, self.t3, self.t4)

    @property
    def offset_us(self) -> int:
        return compute_offset(self.t1, self.t2, self.t3, self.t4)

#! taking the sample with the lowest RTT as the best sample 
#!   |-> 3ashan most likely most accurate

#!"the most trustworthy sample"

def rtt_us(sample) -> int:
    return sample.rtt_us

def best_sample(samples):
    return min(samples, key=rtt_us) if samples else None


def mean_offset(samples):                 #! |-> floor division --> round to a whole number
    return sum(s.offset_us for s in samples) // len(samples) if samples else None


#?------------------------------------------------------------------------------

#!clockSync function:

#* remember the last 10 samples, and average the best 5
#* use the 5 samples with the lowest RTT to compute the offset
#*stores a new sample if there are already 10 samples, the oldest one is dropped automatically
#*sort the window by RTT and keep the first best_k
class ClockSync:
    def __init__(self, window=10, best_k=5):

         
        self.samples = deque(maxlen=window)
        self.best_k = best_k

   
    def add(self, sample):
        self.samples.append(sample)

    def __len__(self):
        return len(self.samples)

    def get_offset(self):               # None if there is no sample yet
        best = sorted(self.samples, key=rtt_us)[:self.best_k]
        return mean_offset(best)


#! self test of the clock

if __name__ == "__main__":
    s = SyncSample(t1=1_000_000, t2=740_000, t3=745_000, t4=1_085_000)
    slow = SyncSample(t1=1_000_000, t2=740_000, t3=745_000, t4=1_185_000)

    assert s.rtt_us == 80_000, s.rtt_us
    assert s.offset_us == -300_000, s.offset_us
    assert server_to_local(500_000, s.offset_us) == 800_000
    assert local_to_server(800_000, s.offset_us) == 500_000

    best = best_sample([slow, s])
    assert best is s
    assert best_sample([]) is None

    for name, smp in (("fast", s), ("slow", slow)):
        print(f"{name}: RTT {smp.rtt_us / 1000:.1f} ms, offset {smp.offset_us / 1000:.1f} ms")
    print(f"best sample (lowest RTT): RTT {best.rtt_us / 1000:.1f} ms, "
          f"offset {best.offset_us / 1000:.1f} ms")

    cs = ClockSync(window=3, best_k=1)
    assert cs.get_offset() is None
    cs.add(slow)
    cs.add(s)
    assert cs.get_offset() == s.offset_us     # lowest RTT wins
    print("clock_sync OK")