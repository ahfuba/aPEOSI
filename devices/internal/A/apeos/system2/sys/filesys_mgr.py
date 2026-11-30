import os
import json
import shutil
from datetime import datetime

class FileSystemManager:
    """
    Manages the virtual file system of aPEOSI.

    It treats subdirectories inside a 'disks' folder at the project root
    as mountable drives for the emulated OS.
    """

    def __init__(self, kernel, project_root):
        """
        Initializes the FileSystemManager.

        :param kernel: The main kernel instance.
        :param project_root: The absolute path to the aPEOSI project root.
        """
        self.kernel = kernel
        self.project_root = project_root
        # Use 'devices' folder at project root as the source for drives
        self.disks_path = os.path.join(self.project_root, 'devices')
        self.mounted_drives = {}  # e.g., {'A:': {'path': '...', 'type': '...'}}
        self.current_drive = None
        self.current_path = '/'  # Path relative to the current drive
        self.trashbin_path = None # Will be initialized after mounting
        # aPEOSI's own code: devices/internal/A/apeos (this file is in apeos/system2/sys)
        self.system_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

        self._mount_drives()

        if 'A:' in self.mounted_drives:
            self.current_drive = 'A:'
        elif self.mounted_drives:
            # Fallback to the first available drive if A: is not found
            self.current_drive = sorted(self.mounted_drives.keys())[0]
        else:
            print("FSManager Warning: No drives found in 'devices' directory.")
        
        # Initialize trashbin on drive A: if it exists
        if 'A:' in self.mounted_drives:
            self.trashbin_path = self._get_host_path('A:/user/trashbin')

    def _mount_drives(self):
        """
        Scans the 'disks' directory and mounts found drives.
        A drive is a subdirectory in the 'disks' folder.
        """
        if not os.path.isdir(self.disks_path):
            print(f"FSManager Info: 'devices' directory not found at {self.disks_path}. Creating it.")
            try:
                os.makedirs(self.disks_path)
            except OSError as e:
                print(f"FSManager FATAL: Could not create 'devices' directory: {e}")
                return

        # Scan subdirectories within 'devices' (like 'internal', 'external')
        for device_type_folder in os.listdir(self.disks_path):
            device_type_path = os.path.join(self.disks_path, device_type_folder)
            if os.path.isdir(device_type_path):
                # Now scan for actual drives (like 'A', 'B') inside the type folder
                for drive_name in os.listdir(device_type_path):
                    drive_path = os.path.join(device_type_path, drive_name)
                    if os.path.isdir(drive_path):
                        drive_letter = f"{drive_name.upper()}:"
                        drive_info = self._read_drive_config(drive_path)
                        self.mounted_drives[drive_letter] = {
                            'path': drive_path,
                            'type': drive_info.get('type', 'generic'),
                            'label': drive_info.get('label', 'No Label')
                        }
                        print(f"FSManager: Mounted drive {drive_letter} ({drive_info.get('type', 'generic')})")

    def _read_drive_config(self, drive_path):
        """
        Reads a 'disk.json' config file from a drive's root directory.
        Returns a dictionary with config data, or an empty one if not found.
        """
        config_path = os.path.join(drive_path, 'disk.json')
        if os.path.isfile(config_path):
            try:
                with open(config_path, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                print(f"FSManager Warning: Could not read or parse {config_path}: {e}")
        return {}

    def get_full_current_path(self):
        """Returns the full virtual path, e.g., 'A:/system'."""
        if not self.current_drive:
            return "[no drive]"
        return self.current_drive + self.current_path

    def _resolve(self, virtual_path):
        """
        Resolves a virtual path like 'A:/basic', 'B:', '../x' or 'basic\\x'.
        Returns (drive_letter, virtual_path_on_drive, host_path), or None if
        the drive doesn't exist.

        '.' and '..' are resolved here, on the virtual path, so '..' at a
        drive's root simply stays at the root (as in DOS). A path can never
        leave its drive.
        """
        path = virtual_path.replace('\\', '/').strip()
        if len(path) >= 2 and path[1] == ':' and path[0].isalpha():
            drive, rest = f"{path[0].upper()}:", path[2:]
            base = [] if rest.startswith('/') or rest == '' else None
        else:
            if not self.current_drive:
                return None
            drive, rest = self.current_drive, path
            base = [] if rest.startswith('/') else None
        if drive not in self.mounted_drives:
            return None
        if base is None:  # relative: start from the current directory (on that drive)
            start = self.current_path if drive == self.current_drive else '/'
            base = [p for p in start.split('/') if p]
        parts = base
        for part in rest.split('/'):
            if part in ('', '.'):
                continue
            if ':' in part:
                # A drive letter in the middle of a path ("../C:/x") would make the
                # host jump to another drive on Windows: never a valid aPEOSI path.
                return None
            if part == '..':
                if parts:
                    parts.pop()
            else:
                parts.append(part)
        root = os.path.abspath(self.mounted_drives[drive]['path'])
        host = os.path.abspath(os.path.join(root, *parts))
        try:
            inside = os.path.commonpath([root, host]) == root
        except ValueError:  # on another host drive altogether (Windows)
            inside = False
        if not inside:
            return None
        return drive, '/' + '/'.join(parts), host

    def _get_host_path(self, virtual_path):
        """Converts a virtual path (e.g., 'A:/system') to a real host path, or None."""
        resolved = self._resolve(virtual_path)
        return resolved[2] if resolved else None

    def _protected(self, host_path):
        """
        True if changing host_path would damage aPEOSI itself. The OS's code
        lives on drive A: (A:/apeos), so it, and every folder that contains it,
        is off limits for writing, moving and deleting.
        """
        target = os.path.abspath(host_path)
        system = self.system_path
        try:
            return os.path.commonpath([target, system]) in (target, system)
        except ValueError:  # different drives on Windows
            return False

    def _denied(self, path):
        return f"Access denied: '{path}' is part of the aPEOSI system."

    def list_directory(self, path='.'):
        """
        Lists contents of a directory, providing details for each item.
        Returns a list of dictionaries, each with 'name', 'type', 'size', 'modified'.
        """
        host_path = self._get_host_path(path)
        if not host_path or not os.path.isdir(host_path):
            if host_path and not os.path.isdir(host_path):
                return f"Error: '{path}' is not a directory."
            return f"Error: Directory '{path}' not found."

        detailed_contents = []
        for item_name in os.listdir(host_path):
            item_path = os.path.join(host_path, item_name)
            try:
                stat = os.stat(item_path)
                item_type = '<DIR>' if os.path.isdir(item_path) else ''
                detailed_contents.append({
                    'name': item_name,
                    'type': item_type,
                    'size': stat.st_size,
                    'modified': stat.st_mtime
                })
            except OSError:
                # Could be a broken symlink or permission error, skip it
                continue
        return detailed_contents

    def read_file(self, path):
        """Reads the content of a file in the virtual file system."""
        host_path = self._get_host_path(path)
        if not host_path or not os.path.exists(host_path):
            return f"Error: File '{path}' not found."
        if os.path.isdir(host_path):
            return f"Error: '{path}' is a directory, not a file."
        try:
            with open(host_path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
        except IOError as e:
            return f"Error reading file '{path}': {e}"

    def write_file(self, path, content):
        """Writes content to a file in the virtual file system, overwriting it."""
        host_path = self._get_host_path(path)
        if not host_path:
            return f"Error: Invalid path '{path}'."
        if self._protected(host_path):
            return self._denied(path)
        if os.path.isdir(host_path):
            return f"Error: Cannot write to '{path}', it is a directory."
        
        try:
            with open(host_path, 'w', encoding='utf-8') as f:
                f.write(content)
            return None # Success
        except IOError as e:
            return f"Error writing to file '{path}': {e}"

    def create_directory(self, path):
        """Creates a new directory."""
        host_path = self._get_host_path(path)
        if not host_path:
            return f"Error: Invalid path '{path}'."
        if self._protected(host_path):
            return self._denied(path)
        if os.path.exists(host_path):
            return f"Error: Directory or file '{path}' already exists."
        try:
            os.makedirs(host_path)
            return None # Success
        except OSError as e:
            return f"Error creating directory '{path}': {e}"

    def remove_directory(self, path):
        """Removes an empty directory."""
        host_path = self._get_host_path(path)
        if not host_path or not os.path.isdir(host_path):
            return f"Error: '{path}' is not a directory."
        if self._protected(host_path):
            return self._denied(path)
        try:
            os.rmdir(host_path)
            return None # Success
        except OSError:
            # This can fail if the directory is not empty
            return f"Error: Directory '{path}' is not empty or could not be removed."

    def move_to_trash(self, path):
        """Moves a file or directory to the trashbin."""
        if not self.trashbin_path:
            return "Error: Trashbin is not configured."

        host_path = self._get_host_path(path)
        if not host_path or not os.path.exists(host_path):
            return f"Error: File or directory '{path}' not found."
        if self._protected(host_path):
            return self._denied(path)
        trash = os.path.abspath(self.trashbin_path)
        if os.path.commonpath([os.path.abspath(host_path), trash]) == os.path.abspath(host_path):
            return f"Error: '{path}' contains the trashbin; it can't be moved into itself."

        # Create trashbin if it doesn't exist
        if not os.path.exists(self.trashbin_path):
            try:
                os.makedirs(self.trashbin_path)
            except OSError as e:
                return f"Error: Could not create trashbin directory: {e}"

        # Create a unique name for the trashed item to avoid conflicts
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        base_name = os.path.basename(host_path)
        trash_name = f"{base_name}.{timestamp}"
        destination_path = os.path.join(self.trashbin_path, trash_name)

        try:
            shutil.move(host_path, destination_path)
            return None # Success
        except OSError as e:
            return f"Error moving '{path}' to trash: {e}"

    def force_delete(self, path):
        """Permanently deletes a file or directory."""
        host_path = self._get_host_path(path)
        if not host_path or not os.path.exists(host_path):
            return f"Error: File or directory '{path}' not found."
        if self._protected(host_path):
            return self._denied(path)

        try:
            if os.path.isfile(host_path) or os.path.islink(host_path):
                os.remove(host_path)
            elif os.path.isdir(host_path):
                shutil.rmtree(host_path)
            else:
                return f"Error: '{path}' is not a file or directory."
            return None # Success
        except OSError as e:
            return f"Error deleting '{path}': {e}"


    def change_directory(self, path):
        """
        Changes the current directory, and the current drive if the path
        names one ('B:', 'B:/games', '..'). Returns an error message, or None.
        """
        if not self.current_drive:
            return "Error: No drive is currently selected."
        resolved = self._resolve(path)
        if resolved is None:
            drive = path[:2].upper() if len(path) >= 2 and path[1] == ':' else None
            if drive and drive not in self.mounted_drives:
                return f"Error: Drive '{drive}' not found."
            return f"Error: Path '{path}' is invalid or not found."
        drive, virtual, host = resolved
        if not os.path.isdir(host):
            return f"Error: '{path}' is not a directory."
        self.current_drive, self.current_path = drive, virtual
        return None
