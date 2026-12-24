# -*- coding: utf-8 -*-
"""Glosario genérico de Android, disponible para cualquier perfil.

Un perfil lo incluye en su lista ``family_docs`` con ``{"include": "android"}``;
si no lo menciona, se añade al final.
"""

ANDROID_FAMILY_DOCS = [
    {
        "needles": [
            "firebase",
            "fcm",
            "messaging"
        ],
        "summary": "Traza de mensajería push Firebase/FCM.",
        "details": [
            "Afecta a token, recepcion o procesado de mensajes push.",
            "Normalmente está relacionado con avisos remotos o sincronización iniciada por backend.",
            "Segun la documentacion de Firebase Cloud Messaging, FCM permite recibir mensajes o datos desde un servidor hacia la app Android."
        ],
        "source": "Inferido por nombres Firebase/FCM/Messaging y documentacion Firebase (https://firebase.google.com/docs/cloud-messaging)."
    },
    {
        "needles": [
            "location[",
            " fused ",
            " hacc=",
            " vacc=",
            " gps ",
            "network "
        ],
        "summary": "Lectura de ubicación Android del terminal.",
        "details": [
            "Es una posición capturada por Android para ubicar el dispositivo durante la operativa.",
            "El proveedor fused combina fuentes como GPS, WiFi, red movil y sensores para dar una posición única.",
            "La precisión horizontal y vertical se expresa en metros; cuanto menor es el valor, más fiable es la posición."
        ],
        "source": "Basado en android.location.Location (https://developer.android.com/reference/android/location/Location)."
    },
    {
        "needles": [
            "worker",
            "workmanager"
        ],
        "summary": "Proceso automático ejecutado por Android WorkManager.",
        "details": [
            "La app está ejecutando una tarea background fuera del flujo visual principal.",
            "Puede corresponder a sincronización, firma, envío diferido, limpieza de notificaciones o mantenimiento local.",
            "La frecuencia depende del worker concreto y de Android: WorkManager decide cuándo ejecutarlo si hay restricciones de batería, red o sistema.",
            "Las trazas execute/success solo delimitan la ejecución del worker; el evento intermedio indica el proceso funcional que ha corrido."
        ],
        "source": "Inferido por familia Worker/WorkManager en el APK y documentacion Android (https://developer.android.com/reference/androidx/work/WorkManager)."
    },
    {
        "needles": [
            "activity",
            "oncreate",
            "onstart",
            "onresume",
            "onpause",
            "onstop",
            "ondestroy"
        ],
        "summary": "Traza del ciclo de vida de una pantalla Android.",
        "details": [
            "Android llama a callbacks como onCreate/onStart/onResume/onPause/onStop/onDestroy cuando una pantalla nace, aparece, se pausa o se destruye.",
            "Estas trazas explican cambios de estado de UI, no necesariamente acciones de negocio."
        ],
        "source": "Basado en documentacion oficial Android: Activity lifecycle (https://developer.android.com/guide/components/activities/activity-lifecycle)."
    },
    {
        "needles": [
            "logcat",
            "timber",
            "androidruntime",
            "system.err"
        ],
        "summary": "Traza técnica del sistema de logs Android.",
        "details": [
            "Android logcat mezcla logs de la app, servicios Android, errores runtime y mensajes del sistema.",
            "Si el evento no tiene formato funcional de la app, se interpreta por tag, prioridad y mensaje."
        ],
        "source": "Basado en documentacion oficial Android: Logcat (https://developer.android.com/tools/logcat)."
    }
]
