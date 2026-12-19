/* Integration probe run by the real compositor in a private namespace. */
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/XKB.h>
#include <stdio.h>

int main(void)
{
    Display *d = XOpenDisplay(NULL);
    if (!d)
        return 1;
    int opcode, event, error;
    if (!XQueryExtension(d, "XWAYLAND", &opcode, &event, &error))
        return 2;
    Window w = XCreateSimpleWindow(d, DefaultRootWindow(d), 40, 50, 160, 100,
                                   0, 0, 0xcc2200);
    XStoreName(d, w, "Dyne probe");
    XSelectInput(d, w, ExposureMask | KeyPressMask | ButtonPressMask);
    XMapWindow(d, w);
    FILE *log = fopen("/run/test/client.log", "w");
    if (!log)
        return 3;
    for (;;) {
        XEvent e;
        XNextEvent(d, &e);
        if (e.type == Expose) {
            XClearWindow(d, w);
            XFlush(d);
            fputs("expose\n", log);
        } else if (e.type == KeyPress) {
            char text[16];
            if (XLookupString(&e.xkey, text, sizeof(text), NULL, NULL) == 1)
                fprintf(log, "key %c\n", text[0]);
        } else if (e.type == ButtonPress) {
            fprintf(log, "button %u\n", e.xbutton.button);
        }
        fflush(log);
    }
}
