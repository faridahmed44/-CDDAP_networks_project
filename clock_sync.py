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

