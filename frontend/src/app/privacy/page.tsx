export const metadata = { title: "Privacy" };

export default function Privacy() {
  return (
    <article className="mx-auto max-w-[780px] px-5 pt-12">
      <h1 className="text-[42px]">Privacy</h1>
      <p className="mt-4 rounded-2xl bg-[#fbf1dc] px-4 py-3 text-sm text-[#7a5a14]">Draft summary of how this website handles data. The agency's final, legally reviewed privacy policy will replace this page before launch.</p>
      <div className="mt-8 space-y-5 text-[16px] leading-relaxed">
        <h2 className="text-2xl">What brands can see</h2>
        <p>Only approved profile details: model ID, display name, age (calculated from date of birth), general city and work locations, languages, categories, optional measurements or appearance if the model chose to show them, portfolio photos, badges and approved follower count. Rates are shown only if the agency's pricing policy allows.</p>
        <h2 className="text-2xl">What stays private</h2>
        <p>Phone number, email, legal name, date of birth, residential address, Instagram username and link, original photo files, identity documents, internal notes, payouts and agency margins. These are never shown to brands or the public and are visible only to authorised agency staff.</p>
        <h2 className="text-2xl">Photos</h2>
        <p>Original uploads are stored privately. Published versions are re-encoded and location (GPS) and camera metadata are removed. Photos appear automatically on live profiles. We can't prevent someone from recognising or reverse-searching a published photo.</p>
        <h2 className="text-2xl">Brand data</h2>
        <p>Contact details entered in enquiries are visible only to authorised agency staff and are not shared with models automatically.</p>
        <h2 className="text-2xl">Your choices</h2>
        <p>Models can edit their profile, unpublish it, withdraw consent and request account deletion from account settings. To report a profile or photo, use the contact page.</p>
      </div>
    </article>
  );
}
