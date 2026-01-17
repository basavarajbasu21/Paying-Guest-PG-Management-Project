# required to make this folder a python package
# In your app initialization (e.g., app.py or __init__.py)
import os
from flask import Flask

app = Flask(__name__)

# Define the file_size filter
def file_size_filter(path):
    """Get file size from path"""
    try:
        if os.path.exists(path):
            size = os.path.getsize(path)
            # Convert to human readable format
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size < 1024.0:
                    return f"{size:.1f} {unit}"
                size /= 1024.0
            return f"{size:.1f} TB"
    except:
        pass
    return "Unknown"

# Register the filter
app.jinja_env.filters['file_size'] = file_size_filter