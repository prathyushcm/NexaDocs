
import streamlit as st
from supabase_client import test_supabase_connection

st.title("NexaDocs - Supabase Connection Test")

if st.button("Test Supabase Connection"):
    success, message = test_supabase_connection()

    if success:
        st.success(message)
    else:
        st.error(message)
