import os
import faulthandler
_trace = open(os.path.join(os.environ['HOME'], 'bootstrap-%s.txt' % os.getpid()), 'w')
_trace.write('interpreter started\n')
_trace.flush()
faulthandler.dump_traceback_later(3, file=_trace)
