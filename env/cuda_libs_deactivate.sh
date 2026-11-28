# Restores LD_LIBRARY_PATH when the langtutor env is deactivated.
if [ -n "${_LANGTUTOR_OLD_LD_LIBRARY_PATH:-}" ]; then
  export LD_LIBRARY_PATH="$_LANGTUTOR_OLD_LD_LIBRARY_PATH"
else
  unset LD_LIBRARY_PATH
fi
unset _LANGTUTOR_OLD_LD_LIBRARY_PATH
