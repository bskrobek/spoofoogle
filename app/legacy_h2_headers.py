"""Trim legacy HTTP field OWS before strict validation, without changing HPACK."""
def normalize_outer_whitespace(connection,on_changed=None):
    decode=connection.decoder.decode
    def compatible_decode(*args,**kwargs):
        result=[];changed=0
        for header in decode(*args,**kwargs):
            name,value=header
            pseudo=name.startswith(b':') if isinstance(name,bytes) else name.startswith(':')
            trimmed=value if pseudo else value.strip(b' \t' if isinstance(value,bytes) else ' \t')
            if trimmed!=value:
                changed+=1
                header=(name,trimmed) if type(header) is tuple else type(header)(name,trimmed)
            result.append(header)
        if changed and on_changed is not None:on_changed(changed)
        return result
    connection.decoder.decode=compatible_decode
