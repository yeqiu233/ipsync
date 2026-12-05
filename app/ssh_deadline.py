"""Bound SSH channel requests, including exec acknowledgement, without replay."""
import threading
import time

class Watch:
    def __init__(self,channel,seconds,stopped=lambda:False):
        self.channel=channel
        self.expired=threading.Event()
        self.done=threading.Event()
        self.deadline=time.monotonic()+max(0,seconds)
        self.stopped=stopped
        threading.Thread(target=self.run,daemon=True,name='ssh-channel-deadline').start()

    def run(self):
        while not self.done.is_set():
            if self.stopped() or time.monotonic()>=self.deadline:
                if self.done.is_set():return
                self.expired.set()
                try:self.channel.close()
                except Exception:pass
                return
            self.done.wait(min(.1,max(0,self.deadline-time.monotonic())))

    def finish(self):
        self.done.set()
