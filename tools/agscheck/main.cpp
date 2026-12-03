// agscheck: compile AGS 3.5.1 scripts on macOS/Linux with AGS's own native compiler,
// to catch script errors without a Windows build.
//   agscheck header1.ash [header2 ...] -- script.asc
// Inputs must already be preprocessed (see check.py). Prints "file:line: error" and exits 1.
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>
#include "script/cs_compiler.h"
#include "script/cc_options.h"
#include "script/cc_error.h"

static std::string slurp(const char *path) {
    std::ifstream f(path, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}

int main(int argc, char **argv) {
    std::vector<std::string> headers, names;
    std::string main_script, main_name;
    bool after = false;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--") { after = true; continue; }
        if (after) { main_script = slurp(argv[i]); main_name = a; }
        else { headers.push_back(slurp(argv[i])); names.push_back(a); }
    }
    ccRemoveDefaultHeaders();
    for (size_t i = 0; i < headers.size(); i++)
        ccAddDefaultHeader((char *)headers[i].c_str(), (char *)names[i].c_str());
    ccSetSoftwareVersion("3.5.1.22");
    ccSetOption(SCOPT_EXPORTALL, 1);
    ccSetOption(SCOPT_LINENUMBERS, 1);
    ccSetOption(SCOPT_LEFTTORIGHT, 1);
    ccSetOption(SCOPT_OLDSTRINGS, 0);
    ccScript *s = ccCompileText(main_script.c_str(), main_name.c_str());
    if (s == nullptr || ccError) {
        printf("%s:%d: %s\n", (const char *)ccCurScriptName, ccErrorLine, ccErrorString.GetCStr());
        return 1;
    }
    printf("ok\n");
    return 0;
}

// Host callbacks normally supplied by the editor (Editor/Native/script_agsnative.cpp)
#include <utility>
#include "util/string.h"
extern int currentline;
std::pair<AGS::Common::String, AGS::Common::String> cc_error_at_line(const char *error_msg)
{
    return std::make_pair(AGS::Common::String::FromFormat("%s", error_msg), AGS::Common::String());
}
AGS::Common::String cc_error_without_line(const char *error_msg)
{
    return AGS::Common::String::FromFormat("%s", error_msg);
}
