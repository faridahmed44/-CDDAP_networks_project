# -CDDAP_networks_project
!B B H B B Q means big-endian('NETWORK ORDER") having the fields:

Field	   Bytes  	Offset  	Meaning

version	     1	      0     	Protocol version (always 1 for now)
msg_type     1	      1	        Which of the 4 message types this is
seq	         2	     2-3	    Sequence number, wraps at 65536
client_id    1	      4      	Which client sent it
flags	     1	      5     	Bit flags, such as “this is a repeat copy”
timestamp_us 8	     6-13	    The sender’s clock at the moment of sending, in microsecondsgf