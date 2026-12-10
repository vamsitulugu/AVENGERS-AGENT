import sys

import uvicorn

from .server import PORT, create_app

if __name__ == "__main__":
    app = create_app()
    print(f"AVENGERS Computer Service on http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    sys.exit(0)
