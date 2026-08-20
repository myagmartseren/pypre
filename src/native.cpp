// proxy_recrypt._native: CPython bindings for the JHU-MIT Proxy Re-encryption
// Library (proxylib), exposing the AFGH "PRE1" scheme
// (Ateniese-Fu-Green-Hohenberger) over the MIRACL big number library.
// This is the private extension module behind the `proxy_recrypt` package.
//
// Exposed types:   CurveParams, PK_PRE1, SK_PRE1, Ciphertext_PRE1
// Module functions: PRE1_generate_params, PRE1_keygen, PRE1_level1_encrypt,
//                   PRE1_level2_encrypt, PRE1_delegate, PRE1_reencrypt,
//                   PRE1_decrypt, *_from_bytes deserializers.

#define PY_SSIZE_T_CLEAN
#include <zzn.h>
#include <miracl.h>

#include <Python.h>
#include <proxylib.h>
#include <proxylib_pre1.h>

#include <cstring>

// Defined in proxylib_utilities.cpp; controls proxylib's debug printing.
extern BOOL gDebugPrint;

// Scratch buffer size for proxylib serialize() calls.  NOTE: the
// getSerializedSize() implementations in proxylib underestimate the real
// worst case (e.g. a ciphertext can serialize to ~409 bytes while
// getSerializedSize() reports 222), and MIRACL aborts the process on buffer
// overflow, so we always hand serialize() a generously sized buffer.
static const int kSerializeBufSize = 4096;

// A single MIRACL "Big" never legitimately serializes to more than
// PBITS/8 = 64 bytes here; anything larger is corrupt input and would
// overflow the global MIRACL precision (a fatal error), so reject it early.
static const int kMaxSerializedBig = 128;

// Set to 1 once an elliptic curve has been installed into MIRACL's global
// state (by PRE1_generate_params or CurveParams_from_bytes).  Deserializing
// points/field elements before that would abort inside MIRACL.
static int gHaveCurve = 0;

// validateSerializedBigs()
//
// proxylib's charToBig/charToECn/charToZZn2 read native-endian 4-byte length
// prefixes with no bounds checking whatsoever.  Walk the buffer first so that
// malformed Python-supplied bytes raise ValueError instead of over-reading
// (or hitting a fatal MIRACL error).  Returns 1 if `buf` contains exactly
// `numBigs` length-prefixed values, 0 otherwise.
static int validateSerializedBigs(const char *buf, Py_ssize_t bufLen, int numBigs)
{
    Py_ssize_t off = 0;
    for (int i = 0; i < numBigs; i++)
    {
        int len;
        if (off + (Py_ssize_t)sizeof(int) > bufLen)
            return 0;
        memcpy(&len, buf + off, sizeof(int));
        if (len < 0 || len > kMaxSerializedBig)
            return 0;
        off += (Py_ssize_t)sizeof(int) + len;
        if (off > bufLen)
            return 0;
    }
    return off == bufLen;
}

#pragma region Curve Params
typedef struct
{
    PyObject_HEAD
    CurveParams *params;
} PyCurveParams;

static void PyCurveParams_dealloc(PyCurveParams *self)
{
    delete self->params;
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *PyCurveParams_new(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    PyCurveParams *self;
    self = (PyCurveParams *)type->tp_alloc(type, 0);
    if (self != NULL)
    {
        self->params = new CurveParams();
    }
    return (PyObject *)self;
}

static int PyCurveParams_init(PyCurveParams *self, PyObject *args, PyObject *kwds)
{
    if (self->params == NULL)
    {
        self->params = new CurveParams();
    }
    return 0;
}

static PyObject *PyCurveParams_to_bytes(PyCurveParams *self, PyObject *Py_UNUSED(ignored))
{
    char buffer[kSerializeBufSize];
    int len = self->params->serialize(SERIALIZE_BINARY, buffer, kSerializeBufSize);
    if (len <= 0)
    {
        PyErr_SetString(PyExc_RuntimeError, "failed to serialize CurveParams");
        return NULL;
    }
    return PyBytes_FromStringAndSize(buffer, len);
}

static PyMethodDef PyCurveParams_methods[] = {
    {"to_bytes", (PyCFunction)PyCurveParams_to_bytes, METH_NOARGS,
     "Serialize the curve parameters to bytes (SERIALIZE_BINARY)."},
    {NULL} /* Sentinel */
};

static PyGetSetDef PyCurveParams_getsetters[] = {
    {NULL} /* Sentinel */
};

// Define the PyTypeObject for PyCurveParams
static PyTypeObject PyCurveParamsType = {
    PyVarObject_HEAD_INIT(NULL, 0) "proxy_recrypt._native.CurveParams", /* tp_name */
    sizeof(PyCurveParams),                                 /* tp_basicsize */
    0,                                                     /* tp_itemsize */
    (destructor)PyCurveParams_dealloc,                     /* tp_dealloc */
    0,                                                     /* tp_print */
    0,                                                     /* tp_getattr */
    0,                                                     /* tp_setattr */
    0,                                                     /* tp_reserved */
    0,                                                     /* tp_repr */
    0,                                                     /* tp_as_number */
    0,                                                     /* tp_as_sequence */
    0,                                                     /* tp_as_mapping */
    0,                                                     /* tp_hash  */
    0,                                                     /* tp_call */
    0,                                                     /* tp_str */
    0,                                                     /* tp_getattro */
    0,                                                     /* tp_setattro */
    0,                                                     /* tp_as_buffer */
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,              /* tp_flags */
    "PRE1 public curve parameters (shared by all users)",  /* tp_doc */
    0,                                                     /* tp_traverse */
    0,                                                     /* tp_clear */
    0,                                                     /* tp_richcompare */
    0,                                                     /* tp_weaklistoffset */
    0,                                                     /* tp_iter */
    0,                                                     /* tp_iternext */
    PyCurveParams_methods,                                 /* tp_methods */
    0,                                                     /* tp_members */
    PyCurveParams_getsetters,                              /* tp_getset */
    0,                                                     /* tp_base */
    0,                                                     /* tp_dict */
    0,                                                     /* tp_descr_get */
    0,                                                     /* tp_descr_set */
    0,                                                     /* tp_dictoffset */
    (initproc)PyCurveParams_init,                          /* tp_init */
    0,                                                     /* tp_alloc */
    PyCurveParams_new                                      /* tp_new */
};

static PyCurveParams *PyCurveParams_create(void)
{
    PyCurveParams *self = (PyCurveParams *)PyCurveParamsType.tp_alloc(&PyCurveParamsType, 0);
    if (self != NULL)
    {
        self->params = new CurveParams();
    }
    return self;
}

// Raise ValueError (and return 0) if the given params were never generated
// or deserialized.  Running crypto operations on empty parameters would
// trigger fatal errors inside MIRACL (e.g. division by a zero modulus).
static int ensureParams(PyCurveParams *pyParams)
{
    if (pyParams->params == NULL ||
        pyParams->params->p.iszero() ||
        pyParams->params->q.iszero())
    {
        PyErr_SetString(PyExc_ValueError,
                        "curve parameters are not initialized; call "
                        "PRE1_generate_params() or CurveParams_from_bytes() first");
        return 0;
    }
    return 1;
}

#pragma endregion Curve Params

#pragma region Proxy PK PRE1
typedef struct
{
    PyObject_HEAD
    ProxyPK_PRE1 *publicKey;
} PyProxyPK_PRE1;

static void PyProxyPK_PRE1_dealloc(PyProxyPK_PRE1 *self)
{
    delete self->publicKey;
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *PyProxyPK_PRE1_New(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    PyProxyPK_PRE1 *self;
    self = (PyProxyPK_PRE1 *)type->tp_alloc(type, 0);
    if (self != NULL)
    {
        self->publicKey = new ProxyPK_PRE1();
    }
    return (PyObject *)self;
}

static int PyProxyPK_PRE1_init(PyProxyPK_PRE1 *self, PyObject *args, PyObject *kwds)
{
    if (self->publicKey == NULL)
    {
        self->publicKey = new ProxyPK_PRE1();
    }
    return 0;
}

static PyObject *PyProxyPK_PRE1_to_bytes(PyProxyPK_PRE1 *self, PyObject *Py_UNUSED(ignored))
{
    char buffer[kSerializeBufSize];
    int len = self->publicKey->serialize(SERIALIZE_BINARY, buffer, kSerializeBufSize);
    if (len <= 0)
    {
        PyErr_SetString(PyExc_RuntimeError, "failed to serialize PK_PRE1");
        return NULL;
    }
    return PyBytes_FromStringAndSize(buffer, len);
}

static PyMethodDef PyProxyPK_PRE1_methods[] = {
    {"to_bytes", (PyCFunction)PyProxyPK_PRE1_to_bytes, METH_NOARGS,
     "Serialize the public key to bytes (SERIALIZE_BINARY)."},
    {NULL} /* Sentinel */
};

static PyGetSetDef PyProxyPK_PRE1_getsetters[] = {
    {NULL} /* Sentinel */
};

static PyTypeObject PyProxyPK_PRE1Type = {
    PyVarObject_HEAD_INIT(NULL, 0) "proxy_recrypt._native.PK_PRE1", /* tp_name */
    sizeof(PyProxyPK_PRE1),                                /* tp_basicsize */
    0,                                                     /* tp_itemsize */
    (destructor)PyProxyPK_PRE1_dealloc,                    /* tp_dealloc */
    0,                                                     /* tp_print */
    0,                                                     /* tp_getattr */
    0,                                                     /* tp_setattr */
    0,                                                     /* tp_reserved */
    0,                                                     /* tp_repr */
    0,                                                     /* tp_as_number */
    0,                                                     /* tp_as_sequence */
    0,                                                     /* tp_as_mapping */
    0,                                                     /* tp_hash  */
    0,                                                     /* tp_call */
    0,                                                     /* tp_str */
    0,                                                     /* tp_getattro */
    0,                                                     /* tp_setattro */
    0,                                                     /* tp_as_buffer */
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,              /* tp_flags */
    "PRE1 public key (Zpub1, Ppub2)",                      /* tp_doc */
    0,                                                     /* tp_traverse */
    0,                                                     /* tp_clear */
    0,                                                     /* tp_richcompare */
    0,                                                     /* tp_weaklistoffset */
    0,                                                     /* tp_iter */
    0,                                                     /* tp_iternext */
    PyProxyPK_PRE1_methods,                                /* tp_methods */
    0,                                                     /* tp_members */
    PyProxyPK_PRE1_getsetters,                             /* tp_getset */
    0,                                                     /* tp_base */
    0,                                                     /* tp_dict */
    0,                                                     /* tp_descr_get */
    0,                                                     /* tp_descr_set */
    0,                                                     /* tp_dictoffset */
    (initproc)PyProxyPK_PRE1_init,                         /* tp_init */
    0,                                                     /* tp_alloc */
    PyProxyPK_PRE1_New                                     /* tp_new */
};

static PyProxyPK_PRE1 *PyProxyPK_PRE1_create(void)
{
    PyProxyPK_PRE1 *self = (PyProxyPK_PRE1 *)PyProxyPK_PRE1Type.tp_alloc(&PyProxyPK_PRE1Type, 0);
    if (self != NULL)
    {
        self->publicKey = new ProxyPK_PRE1();
    }
    return self;
}

#pragma endregion Proxy PK PRE1

#pragma region Proxy SK PRE1
typedef struct
{
    PyObject_HEAD
    ProxySK_PRE1 *secretKey;
} PyProxySK_PRE1;

static void PyProxySK_PRE1_dealloc(PyProxySK_PRE1 *self)
{
    delete self->secretKey;
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *PyProxySK_PRE1_New(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    PyProxySK_PRE1 *self;
    self = (PyProxySK_PRE1 *)type->tp_alloc(type, 0);
    if (self != NULL)
    {
        self->secretKey = new ProxySK_PRE1();
    }
    return (PyObject *)self;
}

static int PyProxySK_PRE1_init(PyProxySK_PRE1 *self, PyObject *args, PyObject *kwds)
{
    if (self->secretKey == NULL)
    {
        self->secretKey = new ProxySK_PRE1();
    }
    return 0;
}

static PyObject *PyProxySK_PRE1_to_bytes(PyProxySK_PRE1 *self, PyObject *Py_UNUSED(ignored))
{
    char buffer[kSerializeBufSize];
    int len = self->secretKey->serialize(SERIALIZE_BINARY, buffer, kSerializeBufSize);
    if (len <= 0)
    {
        PyErr_SetString(PyExc_RuntimeError, "failed to serialize SK_PRE1");
        return NULL;
    }
    return PyBytes_FromStringAndSize(buffer, len);
}

static PyMethodDef PyProxySK_PRE1_methods[] = {
    {"to_bytes", (PyCFunction)PyProxySK_PRE1_to_bytes, METH_NOARGS,
     "Serialize the secret key to bytes (SERIALIZE_BINARY)."},
    {NULL} /* Sentinel */
};

// Define the PyTypeObject for PyProxySK_PRE1
static PyTypeObject PyProxySK_PRE1Type = {
    PyVarObject_HEAD_INIT(NULL, 0) "proxy_recrypt._native.SK_PRE1", /* tp_name */
    sizeof(PyProxySK_PRE1),                                /* tp_basicsize */
    0,                                                     /* tp_itemsize */
    (destructor)PyProxySK_PRE1_dealloc,                    /* tp_dealloc */
    0,                                                     /* tp_print */
    0,                                                     /* tp_getattr */
    0,                                                     /* tp_setattr */
    0,                                                     /* tp_reserved */
    0,                                                     /* tp_repr */
    0,                                                     /* tp_as_number */
    0,                                                     /* tp_as_sequence */
    0,                                                     /* tp_as_mapping */
    0,                                                     /* tp_hash  */
    0,                                                     /* tp_call */
    0,                                                     /* tp_str */
    0,                                                     /* tp_getattro */
    0,                                                     /* tp_setattro */
    0,                                                     /* tp_as_buffer */
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,              /* tp_flags */
    "PRE1 secret key (a1, a2)",                            /* tp_doc */
    0,                                                     /* tp_traverse */
    0,                                                     /* tp_clear */
    0,                                                     /* tp_richcompare */
    0,                                                     /* tp_weaklistoffset */
    0,                                                     /* tp_iter */
    0,                                                     /* tp_iternext */
    PyProxySK_PRE1_methods,                                /* tp_methods */
    0,                                                     /* tp_members */
    0,                                                     /* tp_getset */
    0,                                                     /* tp_base */
    0,                                                     /* tp_dict */
    0,                                                     /* tp_descr_get */
    0,                                                     /* tp_descr_set */
    0,                                                     /* tp_dictoffset */
    (initproc)PyProxySK_PRE1_init,                         /* tp_init */
    0,                                                     /* tp_alloc */
    PyProxySK_PRE1_New                                     /* tp_new */
};

static PyProxySK_PRE1 *PyProxySK_PRE1_create(void)
{
    PyProxySK_PRE1 *self = (PyProxySK_PRE1 *)PyProxySK_PRE1Type.tp_alloc(&PyProxySK_PRE1Type, 0);
    if (self != NULL)
    {
        self->secretKey = new ProxySK_PRE1();
    }
    return self;
}

#pragma endregion Proxy SK PRE1

#pragma region Proxy Ciphertext PRE1
typedef struct
{
    PyObject_HEAD
    ProxyCiphertext_PRE1 *ciphertext;
} PyProxyCiphertext_PRE1;

static void PyProxyCiphertext_PRE1_dealloc(PyProxyCiphertext_PRE1 *self)
{
    delete self->ciphertext;
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *PyProxyCiphertext_PRE1_New(PyTypeObject *type, PyObject *args, PyObject *kwds)
{
    PyProxyCiphertext_PRE1 *self;
    self = (PyProxyCiphertext_PRE1 *)type->tp_alloc(type, 0);
    if (self != NULL)
    {
        self->ciphertext = new ProxyCiphertext_PRE1();
    }
    return (PyObject *)self;
}

static int PyProxyCiphertext_PRE1_init(PyProxyCiphertext_PRE1 *self, PyObject *args, PyObject *kwds)
{
    if (self->ciphertext == NULL)
    {
        self->ciphertext = new ProxyCiphertext_PRE1();
    }
    return 0;
}

static PyObject *PyProxyCiphertext_PRE1_to_bytes(PyProxyCiphertext_PRE1 *self, PyObject *Py_UNUSED(ignored))
{
    char buffer[kSerializeBufSize];
    int len = self->ciphertext->serialize(SERIALIZE_BINARY, buffer, kSerializeBufSize);
    if (len <= 0)
    {
        PyErr_SetString(PyExc_RuntimeError, "failed to serialize Ciphertext_PRE1");
        return NULL;
    }
    return PyBytes_FromStringAndSize(buffer, len);
}

static PyObject *PyProxyCiphertext_PRE1_get_type(PyProxyCiphertext_PRE1 *self, void *closure)
{
    return PyLong_FromLong((long)self->ciphertext->type);
}

static PyMethodDef PyProxyCiphertext_PRE1_methods[] = {
    {"to_bytes", (PyCFunction)PyProxyCiphertext_PRE1_to_bytes, METH_NOARGS,
     "Serialize the ciphertext to bytes (SERIALIZE_BINARY)."},
    {NULL} /* Sentinel */
};

static PyGetSetDef PyProxyCiphertext_PRE1_getsetters[] = {
    {"type", (getter)PyProxyCiphertext_PRE1_get_type, NULL,
     "Ciphertext type: 0=CIPH_FIRST_LEVEL, 1=CIPH_SECOND_LEVEL, 2=CIPH_REENCRYPTED (read-only)", NULL},
    {NULL} /* Sentinel */
};

static PyTypeObject PyProxyCiphertext_PRE1Type = {
    PyVarObject_HEAD_INIT(NULL, 0) "proxy_recrypt._native.Ciphertext_PRE1", /* tp_name */
    sizeof(PyProxyCiphertext_PRE1),                        /* tp_basicsize */
    0,                                                     /* tp_itemsize */
    (destructor)PyProxyCiphertext_PRE1_dealloc,            /* tp_dealloc */
    0,                                                     /* tp_print */
    0,                                                     /* tp_getattr */
    0,                                                     /* tp_setattr */
    0,                                                     /* tp_reserved */
    0,                                                     /* tp_repr */
    0,                                                     /* tp_as_number */
    0,                                                     /* tp_as_sequence */
    0,                                                     /* tp_as_mapping */
    0,                                                     /* tp_hash  */
    0,                                                     /* tp_call */
    0,                                                     /* tp_str */
    0,                                                     /* tp_getattro */
    0,                                                     /* tp_setattro */
    0,                                                     /* tp_as_buffer */
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,              /* tp_flags */
    "PRE1 ciphertext (first-level, second-level or re-encrypted)", /* tp_doc */
    0,                                                     /* tp_traverse */
    0,                                                     /* tp_clear */
    0,                                                     /* tp_richcompare */
    0,                                                     /* tp_weaklistoffset */
    0,                                                     /* tp_iter */
    0,                                                     /* tp_iternext */
    PyProxyCiphertext_PRE1_methods,                        /* tp_methods */
    0,                                                     /* tp_members */
    PyProxyCiphertext_PRE1_getsetters,                     /* tp_getset */
    0,                                                     /* tp_base */
    0,                                                     /* tp_dict */
    0,                                                     /* tp_descr_get */
    0,                                                     /* tp_descr_set */
    0,                                                     /* tp_dictoffset */
    (initproc)PyProxyCiphertext_PRE1_init,                 /* tp_init */
    0,                                                     /* tp_alloc */
    PyProxyCiphertext_PRE1_New                             /* tp_new */
};

static PyProxyCiphertext_PRE1 *PyProxyCiphertext_PRE1_create(void)
{
    PyProxyCiphertext_PRE1 *self =
        (PyProxyCiphertext_PRE1 *)PyProxyCiphertext_PRE1Type.tp_alloc(&PyProxyCiphertext_PRE1Type, 0);
    if (self != NULL)
    {
        self->ciphertext = new ProxyCiphertext_PRE1();
    }
    return self;
}

#pragma endregion Proxy Ciphertext PRE1

#pragma region PRE 1 Functions

static PyObject *PyPRE1_generate_params(PyObject *self, PyObject *args)
{
    PyCurveParams *pyParams;

    if (!PyArg_ParseTuple(args, "O!", &PyCurveParamsType, &pyParams))
        return NULL;

    if (PRE1_generate_params(*pyParams->params) == FALSE)
    {
        PyErr_SetString(PyExc_RuntimeError, "PRE1_generate_params failed");
        return NULL;
    }

    // proxylib never initializes CurveParams::bits; set it so that the
    // serialized form is deterministic.
    pyParams->params->bits = PBITS;

    gHaveCurve = 1;
    Py_RETURN_TRUE;
}

static PyObject *PyPRE1_keygen(PyObject *self, PyObject *args)
{
    PyCurveParams *pyParams;
    PyProxyPK_PRE1 *pyPublicKey;
    PyProxySK_PRE1 *pySecretKey;

    if (!PyArg_ParseTuple(args, "O!O!O!",
                          &PyCurveParamsType, &pyParams,
                          &PyProxyPK_PRE1Type, &pyPublicKey,
                          &PyProxySK_PRE1Type, &pySecretKey))
        return NULL;

    if (!ensureParams(pyParams))
        return NULL;

    if (PRE1_keygen(*pyParams->params, *pyPublicKey->publicKey,
                    *pySecretKey->secretKey) == FALSE)
    {
        PyErr_SetString(PyExc_RuntimeError, "PRE1_keygen failed");
        return NULL;
    }

    Py_RETURN_TRUE;
}

// Shared implementation of PRE1_level1_encrypt / PRE1_level2_encrypt.
static PyObject *PyPRE1_encrypt_common(PyObject *args, int level)
{
    PyCurveParams *pyParams;
    PyProxyPK_PRE1 *pyPublicKey;
    const char *message;
    Py_ssize_t messageLen;

    if (!PyArg_ParseTuple(args, "O!y#O!",
                          &PyCurveParamsType, &pyParams,
                          &message, &messageLen,
                          &PyProxyPK_PRE1Type, &pyPublicKey))
        return NULL;

    if (!ensureParams(pyParams))
        return NULL;

    CurveParams &params = *pyParams->params;

    // The plaintext is embedded as an element of F_p, so it must be shorter
    // than p (PBITS = 512 bits, i.e. at most 63 bytes).  proxylib's own
    // check in encodePlaintextAsBig()/maxPlaintextSize() is broken (it
    // compares against toint() of a field element), so enforce it here.
    if (((Py_ssize_t)messageLen << 3) >= (Py_ssize_t)bits(params.p))
    {
        PyErr_Format(PyExc_ValueError,
                     "message too long: %zd bytes; PRE1 plaintexts must be "
                     "shorter than p (at most %d bytes)",
                     messageLen, (PBITS / 8) - 1);
        return NULL;
    }

    Big plaintext;
    if (encodePlaintextAsBig(params, (char *)message, (int)messageLen,
                             plaintext) == FALSE)
    {
        PyErr_SetString(PyExc_ValueError, "message too long to encode as plaintext");
        return NULL;
    }

    PyProxyCiphertext_PRE1 *pyCiphertext = PyProxyCiphertext_PRE1_create();
    if (pyCiphertext == NULL)
        return NULL;

    BOOL result;
    if (level == 1)
    {
        result = PRE1_level1_encrypt(params, plaintext, *pyPublicKey->publicKey,
                                     *pyCiphertext->ciphertext);
    }
    else
    {
        result = PRE1_level2_encrypt(params, plaintext, *pyPublicKey->publicKey,
                                     *pyCiphertext->ciphertext);
    }

    if (result == FALSE)
    {
        Py_DECREF(pyCiphertext);
        PyErr_Format(PyExc_RuntimeError, "PRE1_level%d_encrypt failed", level);
        return NULL;
    }

    return (PyObject *)pyCiphertext;
}

static PyObject *PyPRE1_level1_encrypt(PyObject *self, PyObject *args)
{
    return PyPRE1_encrypt_common(args, 1);
}

static PyObject *PyPRE1_level2_encrypt(PyObject *self, PyObject *args)
{
    return PyPRE1_encrypt_common(args, 2);
}

static PyObject *PyPRE1_delegate(PyObject *self, PyObject *args)
{
    PyCurveParams *pyParams;
    PyProxyPK_PRE1 *pyDelegateePK;
    PyProxySK_PRE1 *pyDelegatorSK;

    if (!PyArg_ParseTuple(args, "O!O!O!",
                          &PyCurveParamsType, &pyParams,
                          &PyProxyPK_PRE1Type, &pyDelegateePK,
                          &PyProxySK_PRE1Type, &pyDelegatorSK))
        return NULL;

    if (!ensureParams(pyParams))
        return NULL;

    DelegationKey_PRE1 delegationKey;
    if (PRE1_delegate(*pyParams->params, *pyDelegateePK->publicKey,
                      *pyDelegatorSK->secretKey, delegationKey) == FALSE)
    {
        PyErr_SetString(PyExc_RuntimeError, "PRE1_delegate failed");
        return NULL;
    }

    char buffer[kSerializeBufSize];
    int len = SerializeDelegationKey_PRE1(delegationKey, SERIALIZE_BINARY,
                                          buffer, kSerializeBufSize);
    if (len <= 0)
    {
        PyErr_SetString(PyExc_RuntimeError, "failed to serialize delegation key");
        return NULL;
    }

    return PyBytes_FromStringAndSize(buffer, len);
}

static PyObject *PyPRE1_reencrypt(PyObject *self, PyObject *args)
{
    PyCurveParams *pyParams;
    PyProxyCiphertext_PRE1 *pyCiphertext;
    const char *keyData;
    Py_ssize_t keyLen;

    if (!PyArg_ParseTuple(args, "O!O!y#",
                          &PyCurveParamsType, &pyParams,
                          &PyProxyCiphertext_PRE1Type, &pyCiphertext,
                          &keyData, &keyLen))
        return NULL;

    if (!ensureParams(pyParams))
        return NULL;

    if (pyCiphertext->ciphertext->type != CIPH_SECOND_LEVEL)
    {
        PyErr_SetString(PyExc_ValueError,
                        "only second-level ciphertexts can be re-encrypted");
        return NULL;
    }

    // A serialized delegation key is a single ECn point (two Bigs).
    if (!validateSerializedBigs(keyData, keyLen, 2))
    {
        PyErr_SetString(PyExc_ValueError, "malformed delegation key");
        return NULL;
    }

    DelegationKey_PRE1 delegationKey;
    if (DeserializeDelegationKey_PRE1(delegationKey, SERIALIZE_BINARY,
                                      (char *)keyData, (int)keyLen) == FALSE)
    {
        PyErr_SetString(PyExc_ValueError, "failed to deserialize delegation key");
        return NULL;
    }

    PyProxyCiphertext_PRE1 *pyNewCiphertext = PyProxyCiphertext_PRE1_create();
    if (pyNewCiphertext == NULL)
        return NULL;

    if (PRE1_reencrypt(*pyParams->params, *pyCiphertext->ciphertext,
                       delegationKey, *pyNewCiphertext->ciphertext) == FALSE)
    {
        Py_DECREF(pyNewCiphertext);
        PyErr_SetString(PyExc_RuntimeError, "PRE1_reencrypt failed");
        return NULL;
    }

    return (PyObject *)pyNewCiphertext;
}

static PyObject *PyPRE1_decrypt(PyObject *self, PyObject *args)
{
    PyCurveParams *pyParams;
    PyProxyCiphertext_PRE1 *pyCiphertext;
    PyProxySK_PRE1 *pySecretKey;

    if (!PyArg_ParseTuple(args, "O!O!O!",
                          &PyCurveParamsType, &pyParams,
                          &PyProxyCiphertext_PRE1Type, &pyCiphertext,
                          &PyProxySK_PRE1Type, &pySecretKey))
        return NULL;

    if (!ensureParams(pyParams))
        return NULL;

    Big plaintext;
    if (PRE1_decrypt(*pyParams->params, *pyCiphertext->ciphertext,
                     *pySecretKey->secretKey, plaintext) == FALSE)
    {
        PyErr_SetString(PyExc_RuntimeError, "PRE1_decrypt failed");
        return NULL;
    }

    // Decode the Big back into bytes.  We deliberately do not call proxylib's
    // decodePlaintextFromBig() here: it computes the output length as
    // bits(msg)/8 (rounding *down*), so any message whose leading byte is
    // below 0x80 makes its internal to_binary() call overflow, which is a
    // fatal error in MIRACL (it would terminate the interpreter).  This does
    // the same decoding with a correctly sized buffer.
    char buffer[PBITS / 8 + 16];
    int messageLen = 0;
    if (!plaintext.iszero())
    {
        messageLen = to_binary(plaintext, (int)sizeof(buffer), buffer, FALSE);
        if (messageLen < 0)
        {
            PyErr_SetString(PyExc_RuntimeError, "failed to decode plaintext");
            return NULL;
        }
    }

    return PyBytes_FromStringAndSize(buffer, messageLen);
}

#pragma endregion PRE 1 Functions

#pragma region Deserialization functions

static PyObject *PyCurveParams_from_bytes(PyObject *self, PyObject *args)
{
    const char *data;
    Py_ssize_t dataLen;

    if (!PyArg_ParseTuple(args, "y#", &data, &dataLen))
        return NULL;

    // Serialized params: bits, p, q (Bigs), P (ECn: 2 Bigs), Z (ZZn2: 2
    // Bigs), cube (ZZn2: 2 Bigs) => 9 length-prefixed values.
    if (!validateSerializedBigs(data, dataLen, 9))
    {
        PyErr_SetString(PyExc_ValueError, "malformed CurveParams serialization");
        return NULL;
    }

    // CurveParams::deserialize() reconstructs the ECn/ZZn2 members *before*
    // it installs the curve into MIRACL's global state, which is fatal if no
    // curve has been set up yet in this process.  Pre-read p (the second
    // serialized Big) and install the curve first.
    {
        int len = 0;
        char *cursor = (char *)data;
        (void)charToBig(cursor, &len); // skip "bits"
        cursor += len;
        Big p = charToBig(cursor, &len);
        if (p.iszero())
        {
            PyErr_SetString(PyExc_ValueError, "malformed CurveParams serialization (p is zero)");
            return NULL;
        }
        ecurve((Big)0, (Big)1, p, MR_PROJECTIVE);
    }

    PyCurveParams *pyParams = PyCurveParams_create();
    if (pyParams == NULL)
        return NULL;

    if (pyParams->params->deserialize(SERIALIZE_BINARY, (char *)data,
                                      (int)dataLen) == FALSE)
    {
        Py_DECREF(pyParams);
        PyErr_SetString(PyExc_ValueError, "failed to deserialize CurveParams");
        return NULL;
    }

    gHaveCurve = 1;
    return (PyObject *)pyParams;
}

// Deserializing keys/ciphertexts reconstructs curve points, which requires
// curve parameters to have been generated or deserialized first.
static int ensureCurveReady(void)
{
    if (!gHaveCurve)
    {
        PyErr_SetString(PyExc_RuntimeError,
                        "no curve parameters loaded; call PRE1_generate_params() "
                        "or CurveParams_from_bytes() before deserializing keys or "
                        "ciphertexts");
        return 0;
    }
    return 1;
}

static PyObject *PyPK_PRE1_from_bytes(PyObject *self, PyObject *args)
{
    const char *data;
    Py_ssize_t dataLen;

    if (!PyArg_ParseTuple(args, "y#", &data, &dataLen))
        return NULL;

    if (!ensureCurveReady())
        return NULL;

    // Zpub1 (ZZn2: 2 Bigs) + Ppub2 (ECn: 2 Bigs).
    if (!validateSerializedBigs(data, dataLen, 4))
    {
        PyErr_SetString(PyExc_ValueError, "malformed PK_PRE1 serialization");
        return NULL;
    }

    PyProxyPK_PRE1 *pyPublicKey = PyProxyPK_PRE1_create();
    if (pyPublicKey == NULL)
        return NULL;

    if (pyPublicKey->publicKey->deserialize(SERIALIZE_BINARY, (char *)data,
                                            (int)dataLen) == FALSE)
    {
        Py_DECREF(pyPublicKey);
        PyErr_SetString(PyExc_ValueError, "failed to deserialize PK_PRE1");
        return NULL;
    }

    return (PyObject *)pyPublicKey;
}

static PyObject *PySK_PRE1_from_bytes(PyObject *self, PyObject *args)
{
    const char *data;
    Py_ssize_t dataLen;

    if (!PyArg_ParseTuple(args, "y#", &data, &dataLen))
        return NULL;

    // a1 + a2 (2 Bigs).
    if (!validateSerializedBigs(data, dataLen, 2))
    {
        PyErr_SetString(PyExc_ValueError, "malformed SK_PRE1 serialization");
        return NULL;
    }

    PyProxySK_PRE1 *pySecretKey = PyProxySK_PRE1_create();
    if (pySecretKey == NULL)
        return NULL;

    if (pySecretKey->secretKey->deserialize(SERIALIZE_BINARY, (char *)data,
                                            (int)dataLen) == FALSE)
    {
        Py_DECREF(pySecretKey);
        PyErr_SetString(PyExc_ValueError, "failed to deserialize SK_PRE1");
        return NULL;
    }

    return (PyObject *)pySecretKey;
}

static PyObject *PyCiphertext_PRE1_from_bytes(PyObject *self, PyObject *args)
{
    const char *data;
    Py_ssize_t dataLen;

    if (!PyArg_ParseTuple(args, "y#", &data, &dataLen))
        return NULL;

    if (!ensureCurveReady())
        return NULL;

    // 1 type byte + c1a (ECn: 2 Bigs) + c1b (ZZn2: 2 Bigs) + c2 (ZZn2: 2
    // Bigs).
    if (dataLen < 1 ||
        (unsigned char)data[0] > (unsigned char)CIPH_REENCRYPTED ||
        !validateSerializedBigs(data + 1, dataLen - 1, 6))
    {
        PyErr_SetString(PyExc_ValueError, "malformed Ciphertext_PRE1 serialization");
        return NULL;
    }

    PyProxyCiphertext_PRE1 *pyCiphertext = PyProxyCiphertext_PRE1_create();
    if (pyCiphertext == NULL)
        return NULL;

    if (pyCiphertext->ciphertext->deserialize(SERIALIZE_BINARY, (char *)data,
                                              (int)dataLen) == FALSE)
    {
        Py_DECREF(pyCiphertext);
        PyErr_SetString(PyExc_ValueError, "failed to deserialize Ciphertext_PRE1");
        return NULL;
    }

    return (PyObject *)pyCiphertext;
}

#pragma endregion Deserialization functions

static PyMethodDef module_methods[] = {
    {"PRE1_generate_params", PyPRE1_generate_params, METH_VARARGS,
     "PRE1_generate_params(params) -> True\n\n"
     "Generate curve parameters for the PRE1 scheme into `params` (in place)."},
    {"PRE1_keygen", PyPRE1_keygen, METH_VARARGS,
     "PRE1_keygen(params, pk, sk) -> True\n\n"
     "Generate a PRE1 keypair into `pk` and `sk` (in place)."},
    {"PRE1_level1_encrypt", PyPRE1_level1_encrypt, METH_VARARGS,
     "PRE1_level1_encrypt(params, message: bytes, pk) -> Ciphertext_PRE1\n\n"
     "First-level (non-re-encryptable) encryption of `message` under `pk`.\n"
     "Raises ValueError if the message is too long (max 63 bytes)."},
    {"PRE1_level2_encrypt", PyPRE1_level2_encrypt, METH_VARARGS,
     "PRE1_level2_encrypt(params, message: bytes, pk) -> Ciphertext_PRE1\n\n"
     "Second-level (re-encryptable) encryption of `message` under `pk`.\n"
     "Raises ValueError if the message is too long (max 63 bytes)."},
    {"PRE1_delegate", PyPRE1_delegate, METH_VARARGS,
     "PRE1_delegate(params, delegatee_pk, delegator_sk) -> bytes\n\n"
     "Produce the re-encryption (delegation) key delegator->delegatee."},
    {"PRE1_reencrypt", PyPRE1_reencrypt, METH_VARARGS,
     "PRE1_reencrypt(params, ciphertext, delegation_key: bytes) -> Ciphertext_PRE1\n\n"
     "Transform a second-level ciphertext for the delegator into a\n"
     "re-encrypted ciphertext for the delegatee."},
    {"PRE1_decrypt", PyPRE1_decrypt, METH_VARARGS,
     "PRE1_decrypt(params, ciphertext, sk) -> bytes\n\n"
     "Decrypt a first-level, second-level or re-encrypted ciphertext."},

    {"CurveParams_from_bytes", PyCurveParams_from_bytes, METH_VARARGS,
     "CurveParams_from_bytes(data: bytes) -> CurveParams"},
    {"PK_PRE1_from_bytes", PyPK_PRE1_from_bytes, METH_VARARGS,
     "PK_PRE1_from_bytes(data: bytes) -> PK_PRE1\n\n"
     "Curve parameters must be loaded first."},
    {"SK_PRE1_from_bytes", PySK_PRE1_from_bytes, METH_VARARGS,
     "SK_PRE1_from_bytes(data: bytes) -> SK_PRE1"},
    {"Ciphertext_PRE1_from_bytes", PyCiphertext_PRE1_from_bytes, METH_VARARGS,
     "Ciphertext_PRE1_from_bytes(data: bytes) -> Ciphertext_PRE1\n\n"
     "Curve parameters must be loaded first."},

    {NULL, NULL, 0, NULL}
};

#pragma region Main module init
static struct PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT,
    "_native",
    "Low-level bindings for the JHU-MIT Proxy Re-encryption Library (PRE1 "
    "scheme).  Use the `proxy_recrypt` package instead of importing this "
    "module directly.",
    -1, // m_size
    module_methods,
};

PyMODINIT_FUNC PyInit__native(void);

PyObject *PyInit__native(void)
{
    // Seed proxylib/MIRACL's RNG (from /dev/urandom).  This must happen
    // before any cryptographic operation.
    if (initLibrary() == FALSE)
    {
        PyErr_SetString(PyExc_ImportError,
                        "proxy_recrypt._native: initLibrary() failed "
                        "(could not seed the RNG)");
        return NULL;
    }

    // Keep proxylib's debug output off the interpreter's stdout.
    gDebugPrint = FALSE;

    if (PyType_Ready(&PyCurveParamsType) < 0)
        return NULL;
    if (PyType_Ready(&PyProxyPK_PRE1Type) < 0)
        return NULL;
    if (PyType_Ready(&PyProxySK_PRE1Type) < 0)
        return NULL;
    if (PyType_Ready(&PyProxyCiphertext_PRE1Type) < 0)
        return NULL;

    PyObject *module = PyModule_Create(&module_def);
    if (module == NULL)
        return NULL;

    Py_INCREF(&PyCurveParamsType);
    if (PyModule_AddObject(module, "CurveParams", (PyObject *)&PyCurveParamsType) < 0)
    {
        Py_DECREF(&PyCurveParamsType);
        Py_DECREF(module);
        return NULL;
    }

    Py_INCREF(&PyProxyPK_PRE1Type);
    if (PyModule_AddObject(module, "PK_PRE1", (PyObject *)&PyProxyPK_PRE1Type) < 0)
    {
        Py_DECREF(&PyProxyPK_PRE1Type);
        Py_DECREF(module);
        return NULL;
    }

    Py_INCREF(&PyProxySK_PRE1Type);
    if (PyModule_AddObject(module, "SK_PRE1", (PyObject *)&PyProxySK_PRE1Type) < 0)
    {
        Py_DECREF(&PyProxySK_PRE1Type);
        Py_DECREF(module);
        return NULL;
    }

    Py_INCREF(&PyProxyCiphertext_PRE1Type);
    if (PyModule_AddObject(module, "Ciphertext_PRE1", (PyObject *)&PyProxyCiphertext_PRE1Type) < 0)
    {
        Py_DECREF(&PyProxyCiphertext_PRE1Type);
        Py_DECREF(module);
        return NULL;
    }

    // CIPHERTEXT_TYPE enum values (values of Ciphertext_PRE1.type).
    if (PyModule_AddIntConstant(module, "CIPH_FIRST_LEVEL", CIPH_FIRST_LEVEL) < 0 ||
        PyModule_AddIntConstant(module, "CIPH_SECOND_LEVEL", CIPH_SECOND_LEVEL) < 0 ||
        PyModule_AddIntConstant(module, "CIPH_REENCRYPTED", CIPH_REENCRYPTED) < 0)
    {
        Py_DECREF(module);
        return NULL;
    }

    return module;
}

#pragma endregion Main module init
