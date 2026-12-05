# -*- coding: utf-8 -*-
"""策略包。导入本包即完成内置策略注册，并暴露注册表接口。"""
from policies import registry                                        # noqa: F401
from policies.registry import (describe, get, invoke, names,         # noqa: F401
                               register, status)
from policies import builtin                                         # noqa: F401
from policies import masac                                           # noqa: F401
