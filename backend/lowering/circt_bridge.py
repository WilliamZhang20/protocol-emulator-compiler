"""Read verified CIRCT operations through a small typed C ABI, without JSON."""
import ctypes


class CirctBridgeError(ValueError):
    pass


def load_source_ir(library, mlir):
    try:
        lib = ctypes.CDLL(str(library))
    except OSError as error:
        raise CirctBridgeError(f'cannot load CIRCT bridge: {error}') from error
    callback_type = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p)
    try:
        visit = lib.spatial_visit_frontend
    except AttributeError as error:
        raise CirctBridgeError('CIRCT library lacks spatial_visit_frontend') from error
    visit.argtypes = [ctypes.c_char_p, ctypes.c_size_t, callback_type, ctypes.c_void_p]
    visit.restype = ctypes.c_int
    stack, keys, root, problems = [], [], [], []

    def add(value):
        if not stack:
            if root: raise ValueError('multiple roots')
            root.append(value)
        elif isinstance(stack[-1], list):
            stack[-1].append(value)
        else:
            if keys[-1] is None: raise ValueError('object value has no key')
            key = keys[-1]
            if key in stack[-1]: raise ValueError(f'duplicate key {key}')
            stack[-1][key] = value
            keys[-1] = None

    def event(kind, pointer, size, _):
        try:
            text = ctypes.string_at(pointer, size).decode('utf-8') if size else ''
            if kind in (1, 3):
                value = {} if kind == 1 else []
                add(value)
                stack.append(value)
                keys.append(None)
            elif kind in (2, 4):
                if not stack or (kind == 2) != isinstance(stack[-1], dict) or keys[-1] is not None:
                    raise ValueError('unbalanced container')
                stack.pop()
                keys.pop()
            elif kind == 5:
                if not stack or not isinstance(stack[-1], dict) or keys[-1] is not None:
                    raise ValueError('misplaced key')
                keys[-1] = text
            elif kind == 6: add(text)
            elif kind == 7: add(int(text))
            elif kind == 8:
                if text not in ('0', '1'): raise ValueError('invalid Boolean')
                add(text == '1')
            elif kind == 9: add(None)
            elif kind == 10: problems.append(text)
            else: raise ValueError('unknown visitor event')
            return 0
        except Exception as error:
            problems.append(str(error))
            return 1

    cb = callback_type(event)
    data = mlir.encode('utf-8')
    code = visit(data, len(data), cb, None)
    if code == 4 and problems:
        raise CirctBridgeError(f'language: {problems[0]}')
    if code or problems or stack or len(root) != 1 or not isinstance(root[0], dict):
        raise CirctBridgeError(f'CIRCT source IR verification or visitation failed ({code}): {problems}')
    return root[0]
