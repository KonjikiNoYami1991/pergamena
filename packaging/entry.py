import multiprocessing
import sys

from pergamena.app import main

multiprocessing.freeze_support()
sys.exit(main())
